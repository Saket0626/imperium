"""Reusable local Windows synthesis for a trusted phone speech host."""

from base64 import b64decode, b64encode
from concurrent.futures import Future
from contextlib import suppress
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread
import time

from .bandwidth_speech import pronunciation_preview
from .profiles import validate_communication
from .reasoning import Cancellation


_MAX_AUDIO = 8000 * 45
_MAX_LINE = (_MAX_AUDIO + 2) // 3 * 4 + 16
_TIMEOUT = 10
_ACCENTS = {"british english": "en-GB", "american english": "en-US", "australian english": "en-AU"}
_SCRIPT = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $default = $speaker.Voice.Name
    $installed = @($speaker.GetInstalledVoices() | Where-Object Enabled)
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
        [System.Speech.AudioFormat.EncodingFormat]::ULaw, 8000, 8, 1, 8000, 1, [byte[]]@())
    while ($null -ne ($line = [Console]::ReadLine())) {
        $data = ConvertFrom-Json -InputObject $line
        $voice = $default
        if ($data.locale) {
            $preferred = $installed | Where-Object { $_.VoiceInfo.Culture.Name -eq $data.locale } |
                Select-Object -First 1
            if ($preferred) { $voice = $preferred.VoiceInfo.Name }
        }
        if ($data.voice) {
            $exact = $installed | Where-Object { $_.VoiceInfo.Name -eq $data.voice } | Select-Object -First 1
            if ($exact) { $voice = $exact.VoiceInfo.Name }
        }
        if ($voice -ne $speaker.Voice.Name) { $speaker.SelectVoice($voice) }
        $speaker.Rate = [int]$data.rate
        $buffer = [byte[]]::new(360000)
        $audio = [IO.MemoryStream]::new($buffer, $true)
        try {
            $audio.SetLength(0)
            $speaker.SetOutputToAudioStream($audio, $format)
            $speaker.Speak([string]$data.text)
            $speaker.SetOutputToNull()
            $payload = [Convert]::ToBase64String($buffer, 0, [int]$audio.Length)
            [Console]::WriteLine(('{0}:{1}' -f $data.id, $payload))
        } finally {
            $audio.Dispose()
        }
    }
} finally {
    $speaker.Dispose()
}
"""


def _launch():
    if sys.platform != "win32":
        raise RuntimeError("local-speech-windows-required")
    shell = (
        Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    script = b64encode(_SCRIPT.encode("utf-16-le")).decode("ascii")
    return subprocess.Popen(
        [str(shell), "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def _exchange(process, payload, result):
    try:
        process.stdin.write(payload)
        process.stdin.flush()
        result.set_result(process.stdout.readline(_MAX_LINE + 1))
    except (OSError, ValueError):
        result.set_exception(RuntimeError("local-speech-pipe-unavailable"))


class WindowsPhoneSynthesizer:
    """One in-memory SAPI worker and one pending request, with owned cancellation.

    Each render returns raw 8 kHz mono PCMU. The caller owns this context
    and is responsible for transport pacing and playback evidence.
    """

    def __init__(self):
        self._guard = Lock()
        self._serial = Lock()
        self._closed = False
        self._process: subprocess.Popen[bytes] | None = None
        self._sequence = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _retire(self):
        # Must hold _guard. Killing the owned worker unblocks its private pipes.
        process = self._process
        if process is None:
            return
        if process.poll() is None:
            with suppress(ProcessLookupError):
                process.kill()
        process.wait(timeout=2)
        assert process.stdin is not None and process.stdout is not None
        with suppress(BrokenPipeError):
            process.stdin.close()
        process.stdout.close()
        self._process = None

    def close(self):
        with self._guard:
            self._closed = True
            self._retire()

    def prepare(self):
        """Initialize the default engine with ephemeral, unsent synthetic speech."""
        self({"text": "Ready.", "voice": {}}, Cancellation())

    def __call__(self, reply, cancellation):
        text = reply["text"]
        if type(text) is not str or not 1 <= len(text.strip()) <= 2000 or "\x00" in text:
            raise ValueError("local-speech-text-bounds")
        voice = validate_communication({"voice": reply["voice"]})["voice"]
        if reply.get("apply_pronunciations") is True:
            text = pronunciation_preview(text, voice["pronunciations"])
        saved_voice = voice["voice_id"] or ""
        exact = saved_voice[5:] if saved_voice.startswith("sapi:") else ""
        accent = voice["accent"] or ""
        locale = (_ACCENTS.get(accent.lower(), accent) or voice["language"] or "").replace("_", "-")
        if reply.get("timing", {}).get("style_preview") == "butler":
            exact, locale = "", "en-GB"
        rate = max(-10, min(10, round((voice["speed"] - 1) * 10)))
        cancellation.check()
        if not self._serial.acquire(blocking=False):
            raise RuntimeError("local-speech-busy")
        try:
            with self._guard:
                cancellation.check()
                if self._closed:
                    raise RuntimeError("local-speech-closed")
                if self._process is not None and self._process.poll() is not None:
                    self._retire()
                if self._process is None:
                    self._process = _launch()
                process = self._process
                self._sequence = (self._sequence + 1) % 1000000
                request = self._sequence
            payload = (
                json.dumps({"id": request, "text": text, "rate": rate, "voice": exact, "locale": locale})
                + "\n"
            ).encode("ascii")
            result: Future[bytes] = Future()
            pipe = Thread(target=_exchange, args=(process, payload, result), daemon=True)
            try:
                pipe.start()
                deadline = time.monotonic() + _TIMEOUT
                while not result.done():
                    cancellation.check()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("local-speech-timeout")
                    try:
                        result.result(timeout=min(0.01, remaining))
                    except TimeoutError:
                        continue
                line = result.result()
                prefix = str(request).encode("ascii") + b":"
                if not line.startswith(prefix) or not line.endswith(b"\n") or len(line) > _MAX_LINE:
                    raise RuntimeError("local-speech-invalid-response")
                audio = b64decode(line[len(prefix) :].rstrip(b"\r\n"), validate=True)
                if not 1 <= len(audio) <= _MAX_AUDIO or (
                    audio.startswith(b"RIFF") and audio[8:12] == b"WAVE"
                ):
                    raise RuntimeError("local-speech-invalid-response")
            except BaseException:
                with self._guard:
                    if self._process is process:
                        self._retire()
                raise
            # A complete, validated frame leaves no pending response on the pipe.
            # Drop cancelled audio without discarding the ready worker.
            with self._guard:
                cancellation.check()
                if self._process is not process:
                    raise RuntimeError("local-speech-closed")
                return audio
        finally:
            self._serial.release()
