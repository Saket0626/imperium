"""Replay synthetic phone audio through one authenticated local Vosk/SAPI call."""

import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time
import warnings
import wave

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from test_pilot_bandwidth_voice import BandwidthVoiceTests, media_frame, stream_event
from websockets.exceptions import ConnectionClosed


_SAPI = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$data = [Console]::In.ReadToEnd() | ConvertFrom-Json
$speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
$audio = [IO.MemoryStream]::new()
try {
    $speaker.Rate = [int]$data.rate
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
        8000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $speaker.SetOutputToAudioStream($audio, $format)
    $speaker.Speak([string]$data.text)
    $speaker.SetOutputToNull()
    [Console]::Write([Convert]::ToBase64String($audio.ToArray()))
} finally {
    $speaker.Dispose()
    $audio.Dispose()
}
"""


def synthesize(reply, cancellation):
    """Fixture synthesis in RAM. No SSML or private logged process arguments."""
    import audioop

    cancellation.check()
    speed = reply["voice"].get("speed", 1.0)
    data = json.dumps({"text": reply["text"], "rate": max(-10, min(10, round((speed - 1) * 10)))})
    command = base64.b64encode(_SAPI.encode("utf-16-le")).decode("ascii")
    began = time.monotonic()
    with subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as process:
        try:
            payload = data.encode("ascii")
            while time.monotonic() - began < 10:
                cancellation.check()
                try:
                    output, _ = process.communicate(input=payload, timeout=0.05)
                except subprocess.TimeoutExpired:
                    payload = None
                else:
                    cancellation.check()
                    if process.returncode:
                        raise RuntimeError("local SAPI failed")
                    pcm = base64.b64decode(output, validate=True)
                    assert pcm and pcm[:4] != b"RIFF"
                    return audioop.lin2ulaw(pcm, 2)
            raise TimeoutError("local SAPI timed out")
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()


def input_audio(path):
    import audioop

    if path is None:
        return synthesize({"text": "What time is it?", "voice": {}}, Cancellation())
    with wave.open(str(path), "rb") as source:
        assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (1, 2, 16000)
        pcm = source.readframes(source.getnframes())
    return audioop.lin2ulaw(audioop.ratecv(pcm, 2, 1, 16000, 8000, None)[0], 2)


def trial(model, utterance, sizes, delays):
    fixture = BandwidthVoiceTests()
    fixture.setUp()
    renders = []

    def render(reply, cancellation):
        pcm = synthesize(reply, cancellation)
        renders.append(pcm)
        return pcm

    try:
        with fixture.stream_speech(lambda: OfflineRecognizer(model), render) as (host, client):
            audio = bytes([255]) * 6000 + utterance + bytes([255]) * 14000
            offset = sequence = 0
            began = time.monotonic()
            while offset < len(audio):
                part = audio[offset : offset + sizes[sequence % len(sizes)]]
                try:
                    client.send(media_frame(sequence + 1, part))
                except ConnectionClosed:
                    raise AssertionError(host.report) from None
                offset += len(part)
                jitter = delays[sequence % len(delays)]
                time.sleep(max(0, began + offset / 8000 + jitter - time.monotonic()))
                sequence += 1
            first = json.loads(client.recv(timeout=10))
            assert first["eventType"] == "playAudio", first["eventType"]
            playback = base64.b64decode(first["media"]["payload"], validate=True)
            assert len(playback) == 320 and playback == renders[0][:320]
            for _ in range(5):
                message = json.loads(client.recv(timeout=3))
                assert message["eventType"] == "playAudio"
                playback += base64.b64decode(message["media"]["payload"], validate=True)
            assert playback == renders[0][: len(playback)]
            assert len(set(playback)) > 12
            client.send(json.dumps(stream_event("stop")))
            assert host.done.wait(5), "Stop frame did not settle while the client was open"
        with fixture.store.db() as db:
            turns = db.execute("SELECT role,content FROM messages ORDER BY id").fetchall()
            saved = db.execute("SELECT reply,heard FROM local_voice_turns").fetchall()
        assert [tuple(row) for row in turns] == [("user", "what time is it")]
        assert [tuple(row) for row in saved] == [(None, 0)]
        assert not fixture.payloads and not fixture.model.contexts
        assert host.report["turns"] == 1 and host.report["outcome"] == "carrier-stop", host.report
        assert host.report["playback_evidence"] == "unavailable"
        return {"packet_samples": sizes, "input_packets": sequence, **host.report}
    finally:
        fixture.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Existing local Vosk model directory")
    parser.add_argument(
        "--input", type=Path, help="Optional synthetic 16 kHz mono PCM 'What time is it?' WAV"
    )
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", "'audioop' is deprecated", DeprecationWarning)
        model, utterance = Model(str(args.model)), input_audio(args.input)
        trials = [
            trial(model, utterance, (160,), (0.0,)),
            trial(model, utterance, (80, 240, 160, 320), (0.0,)),
            trial(model, utterance, (160,), (0.0, 0.005, 0.017, -0.004)),
        ]
    print(
        json.dumps(
            {
                "source": args.source,
                "evidence": "loopback, synthetic phone audio, local Vosk and SAPI, no verified playback",
                "input_mulaw_sha256": sha256(utterance).hexdigest(),
                "trials": trials,
                "live_provider_requests": 0,
                "spending_usd": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
