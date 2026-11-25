"""Exact-text narration using a configured, local Pocket TTS sidecar.

This module has no access to accounts, tools, approvals, or provider results.
The caller owns authority and supplies the exact text selected for presentation.
"""

from contextlib import closing
from http.client import HTTPConnection
from io import BytesIO
import struct
from urllib.parse import urlencode
import wave

SAMPLE_RATE = 24000
MAX_SECONDS = 20
MAX_TEXT = 180


class LocalSpeechError(RuntimeError):
    pass


class PocketSpeech:
    """One bounded, non-generative-text request to a loopback speech renderer."""

    def __init__(self, port: int):
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("invalid-local-speech-port")
        self.port = port

    def render(self, text: str, *, current) -> bytes:
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise LocalSpeechError("invalid-local-speech-text")
        if not current():
            raise LocalSpeechError("stale-local-speech")
        form = urlencode({"text": text}).encode("ascii")
        try:
            with closing(HTTPConnection("127.0.0.1", self.port, timeout=8)) as connection:
                connection.request(
                    "POST", "/tts", form, {"Content-Type": "application/x-www-form-urlencoded"}
                )
                with connection.getresponse() as response:
                    if response.status != 200 or response.getheader("Content-Type") != "audio/wav":
                        raise LocalSpeechError("local-speech-unavailable")
                    header = response.read(44)
                    if (
                        len(header) != 44
                        or header[:4] != b"RIFF"
                        or header[8:20] != b"WAVEfmt \x10\x00\x00\x00"
                        or header[20:24] != b"\x01\x00\x01\x00"
                        or struct.unpack_from("<I", header, 24)[0] != SAMPLE_RATE
                        or struct.unpack_from("<I", header, 28)[0] != SAMPLE_RATE * 2
                        or header[32:40] != b"\x02\x00\x10\x00data"
                    ):
                        raise LocalSpeechError("invalid-local-speech-format")
                    pcm = bytearray()
                    while True:
                        if not current():
                            raise LocalSpeechError("stale-local-speech")
                        data = response.read1(8192)
                        if not data:
                            break
                        pcm.extend(data)
                        if len(pcm) > SAMPLE_RATE * 2 * MAX_SECONDS:
                            raise LocalSpeechError("local-speech-too-long")
        except (OSError, ValueError) as error:
            raise LocalSpeechError("local-speech-unavailable") from error
        if not current() or not pcm or len(pcm) % 2:
            raise LocalSpeechError("incomplete-local-speech")
        # Pocket streams with placeholder WAV lengths. Return a closed, valid
        # container rather than trusting those header fields in the browser.
        result = BytesIO()
        with wave.open(result, "wb") as output:
            output.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            output.writeframes(pcm)
        return result.getvalue()
