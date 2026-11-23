"""Run an isolated VANCE audio-native conversation against llama-server."""

import argparse
import audioop
import base64
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
from time import perf_counter, sleep
import wave

from websockets.sync.client import connect


PERSONA = (
    "Respond with interleaved text and audio. "
    "You are VANCE, a considerate conversational assistant. Speak naturally and concisely. "
    "Respond to the meaning of each spoken turn in your own words. "
    "Answer a direct question plainly, and leave space when the answer is complete. "
    "Use specific acknowledgments and follow-up questions only when they fit. "
    "Notice how someone speaks, leave room for a pause, and respond to what they actually tell you. "
    "If someone shares bad news, acknowledge it without claiming to know exactly how they feel. "
    "Keep the conversation going across turns when it makes sense. "
    "This private voice session has no connected apps. Never claim to have taken an external action."
)


@contextmanager
def local_model(executable, model, projector, log_path):
    with socket.socket() as address:
        address.bind(("127.0.0.1", 0))
        port = address.getsockname()[1]
    key = secrets.token_urlsafe(32)
    runtime_env = {name: value for name, value in os.environ.items() if not name.startswith("LLAMA_")}
    runtime_env["LLAMA_API_KEY"] = key
    command = [
        str(executable.resolve()),
        "--model",
        str(model.resolve()),
        "--mmproj",
        str(projector.resolve()),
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
    with (
        log_path.open("xb") as log,
        subprocess.Popen(command, env=runtime_env, stdout=log, stderr=subprocess.STDOUT) as process,
    ):
        try:
            deadline = perf_counter() + 90
            while process.poll() is None and perf_counter() < deadline:
                status = None
                client = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    client.request("GET", "/health", headers={"Authorization": f"Bearer {key}"})
                    with client.getresponse() as response:
                        status = response.status
                except OSError:
                    pass
                finally:
                    client.close()
                if status == 200:
                    yield port, key
                    return
                sleep(0.15)
            raise RuntimeError("audio-native-model-did-not-start")
        finally:
            if process.poll() is None:
                process.terminate()


def receive(ws, deadline):
    remaining = deadline - perf_counter()
    if remaining <= 0:
        raise TimeoutError("audio-native-event-deadline")
    result = json.loads(ws.recv(timeout=remaining))
    if result["type"] == "error":
        raise RuntimeError(result.get("error", {}).get("message", "audio-native-backend-error"))
    return result


def send(ws, event_type, **fields):
    ws.send(json.dumps({"type": event_type, **fields}))


def open_session(ws):
    created = receive(ws, perf_counter() + 12)
    if created["type"] != "session.created":
        raise ValueError("expected-native-voice-session")
    send(
        ws,
        "session.update",
        session={
            "type": "realtime",
            "instructions": PERSONA,
            "output_modalities": ["text", "audio"],
            "max_output_tokens": 96,
            "tool_choice": "none",
        },
    )
    updated = receive(ws, perf_counter() + 12)
    if updated["type"] != "session.updated":
        raise ValueError("native-voice-session-configuration-failed")
    audio = updated["session"]["audio"]
    rates = (audio["input"]["format"]["rate"], audio["output"]["format"]["rate"])
    if any(type(rate) is not int or not 8000 <= rate <= 48000 for rate in rates):
        raise ValueError("native-voice-format-unsupported")
    return rates


def load_wav(path, target_rate):
    with wave.open(str(path), "rb") as wav:
        source_rate = wav.getframerate()
        if (
            wav.getnchannels() != 1
            or wav.getsampwidth() != 2
            or not 8000 <= source_rate <= 48000
            or not 0 < wav.getnframes() <= 20 * source_rate
        ):
            raise ValueError("provide-a-mono-pcm16-wav-up-to-20-seconds")
        pcm = wav.readframes(wav.getnframes())
    return audioop.ratecv(pcm, 2, 1, source_rate, target_rate, None)[0]


def voice_turn(ws, input_rate, output_rate, pcm, *, interrupt=False):
    """Feed paced audio and grade response IDs, first audio and cancellation."""
    frame_bytes = input_rate * 2 // 10
    started = perf_counter()
    for offset in range(0, len(pcm), frame_bytes):
        chunk = pcm[offset : offset + frame_bytes]
        send(ws, "input_audio_buffer.append", audio=base64.b64encode(chunk).decode("ascii"))
        sleep(max(0, started + (offset + len(chunk)) / (input_rate * 2) - perf_counter()))
    started = perf_counter()
    send(ws, "response.create")
    deadline = started + 90
    audio, text = bytearray(), []
    response_id = first_audio = first_text = cancel_started = None
    late_audio = audio_chunks = 0
    while True:
        event = receive(ws, deadline)
        event_type = event["type"]
        arrived = perf_counter()
        if event_type == "response.created":
            if response_id is not None:
                raise ValueError("unexpected-second-native-response")
            response_id = event["response"]["id"]
        elif event_type == "response.done" and event["response"]["id"] == response_id:
            status = event["response"]["status"]
            if status != ("cancelled" if interrupt else "completed") or not audio:
                raise ValueError(f"native-voice-turn-{status}")
            break
        elif response_id is not None and event.get("response_id") == response_id:
            if event_type.startswith("response.function_call"):
                raise ValueError("native-voice-session-issued-an-unavailable-tool-call")
            if event_type == "response.output_text.delta" and cancel_started is None:
                if first_text is None:
                    first_text = arrived
                text.append(event["delta"])
            elif event_type == "response.output_audio.delta":
                chunk = base64.b64decode(event["delta"], validate=True)
                if not chunk or len(chunk) % 2:
                    raise ValueError("invalid-native-audio-frame")
                if cancel_started is not None:
                    late_audio += len(chunk)
                    continue
                if len(audio) + len(chunk) > 30 * output_rate * 2:
                    raise ValueError("native-voice-reply-too-long")
                audio.extend(chunk)
                audio_chunks += 1
                if first_audio is None:
                    first_audio = arrived
                    if interrupt:
                        cancel_started = perf_counter()
                        send(ws, "response.cancel")
    return bytes(audio), {
        "status": status,
        "text": "".join(text),
        "output_rate": output_rate,
        "audio_chunks": audio_chunks,
        "output_seconds": len(audio) / (output_rate * 2),
        "first_text_ms": round((first_text - started) * 1000, 1) if first_text is not None else None,
        "first_audio_ms": round((first_audio - started) * 1000, 1),
        "end_ms": round((arrived - started) * 1000, 1),
        "cancel_to_done_ms": round((arrived - cancel_started) * 1000, 1) if interrupt else None,
        "discarded_audio_bytes_after_cancel": late_audio,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--projector", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New private evidence directory")
    parser.add_argument(
        "--audio", type=Path, nargs="+", required=True, help="Ordered WAV turns for one session"
    )
    parser.add_argument(
        "--cancel-first", action="store_true", help="Stop the first reply after its first audio frame"
    )
    args = parser.parse_args()
    args.output.mkdir()
    with local_model(args.server, args.model, args.projector, args.output / "server.log") as (port, key):
        with (
            connect(
                f"ws://127.0.0.1:{port}/v1/realtime",
                additional_headers={"Authorization": f"Bearer {key}"},
                open_timeout=10,
                close_timeout=1,
                max_size=262144,
                proxy=None,
            ) as ws,
            (args.output / "turns.jsonl").open("x", encoding="utf-8") as journal,
        ):
            input_rate, output_rate = open_session(ws)
            for index, source in enumerate(args.audio, 1):
                pcm = load_wav(source, input_rate)
                reply, metrics = voice_turn(
                    ws, input_rate, output_rate, pcm, interrupt=args.cancel_first and index == 1
                )
                with wave.open(str(args.output / f"reply-{index:02}.wav"), "wb") as clip:
                    clip.setparams((1, 2, output_rate, 0, "NONE", "not compressed"))
                    clip.writeframes(reply)
                record = json.dumps({"turn": index, **metrics})
                journal.write(record + "\n")
                journal.flush()
                print(record, flush=True)


if __name__ == "__main__":
    main()
