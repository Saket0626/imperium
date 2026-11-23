"""Measure PCM arrival from an isolated, warmed Pocket TTS release on loopback."""

import argparse
import audioop
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import struct
import subprocess
from time import perf_counter, sleep
from urllib.parse import urlencode
import wave


FIXTURES = {
    "clock": "It's twelve o'clock in the afternoon.",
    "calendar": "You're free on Thursday at noon and two thirty. Would you like for me to offer Joe both?",
}


def render(port, text, output):
    mono_pcm16 = b"\x01\x00\x01\x00"
    form = urlencode({"text": text}).encode("ascii")
    with closing(HTTPConnection("127.0.0.1", port, timeout=15)) as connection:
        started = perf_counter()
        connection.request("POST", "/tts", form, {"Content-Type": "application/x-www-form-urlencoded"})
        with connection.getresponse() as response:
            if response.status != 200 or response.getheader("Content-Type") != "audio/wav":
                raise ValueError(f"unexpected-audio-response-{response.status}")
            header = response.read(44)
            if (
                len(header) != 44
                or header[:4] != b"RIFF"
                or header[8:20] != b"WAVEfmt \x10\x00\x00\x00"
                or header[20:24] != mono_pcm16
                or header[32:40] != b"\x02\x00\x10\x00data"
            ):
                raise ValueError("unexpected-stream-wav-header")
            sample_rate = struct.unpack_from("<I", header, 24)[0]
            if sample_rate != 24000:
                raise ValueError("unexpected-sample-rate")

            first_pcm_ms = None
            first_signal_ms = None
            pcm = bytearray()
            while chunk := response.read1(8192):
                received_ms = (perf_counter() - started) * 1000
                if first_pcm_ms is None:
                    first_pcm_ms = received_ms
                pcm.extend(chunk)
                if len(pcm) > 15 * sample_rate * 2:
                    raise ValueError("fixture-audio-too-long")
                if first_signal_ms is None and audioop.max(pcm[: len(pcm) // 2 * 2], 2) >= 300:
                    first_signal_ms = received_ms
            complete_ms = (perf_counter() - started) * 1000
    if first_signal_ms is None or len(pcm) % 2:
        raise ValueError("missing-or-incomplete-fixture-audio")
    phone = audioop.ratecv(pcm, 2, 1, sample_rate, 8000, None)[0]
    phone = audioop.ulaw2lin(audioop.lin2ulaw(phone, 2), 2)
    with wave.open(str(output), "wb") as clip:
        clip.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        clip.writeframes(phone)
    return {
        "first_pcm_ms": round(first_pcm_ms, 1),
        "first_signal_ms": round(first_signal_ms, 1),
        "complete_ms": round(complete_ms, 1),
        "audio_seconds": len(pcm) / (sample_rate * 2),
    }


def measure(port, output):
    render(port, "Ready.", output / "warmup.wav")
    with (output / "timing.jsonl").open("x", encoding="utf-8") as timing:
        for repeat in range(1, 6):
            for fixture, text in FIXTURES.items():
                result = render(port, text, output / f"{fixture}-{repeat}.wav")
                row = json.dumps({"fixture": fixture, "repeat": repeat, **result})
                print(row, flush=True)
                timing.write(row + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True, help="Config with local asset paths")
    parser.add_argument("--voice", type=Path, required=True, help="Local public voice embedding")
    parser.add_argument("--output", type=Path, required=True, help="New private evidence directory")
    args = parser.parse_args()
    args.output.mkdir()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with (args.output / "server.log").open("xb") as log:
        command = [
            str(args.exe.resolve()),
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--config",
            str(args.config.resolve()),
            "--default-voice",
            str(args.voice.resolve()),
        ]
        with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT) as server:
            try:
                deadline = perf_counter() + 20
                while perf_counter() < deadline and server.poll() is None:
                    try:
                        with closing(HTTPConnection("127.0.0.1", port, timeout=0.5)) as connection:
                            connection.request("GET", "/health")
                            with connection.getresponse() as response:
                                if response.status == 200:
                                    break
                    except OSError:
                        pass
                    sleep(0.1)
                else:
                    raise RuntimeError("pocket-voice-lab-server-not-ready")
                measure(port, args.output)
            finally:
                if server.poll() is None:
                    server.terminate()


if __name__ == "__main__":
    main()
