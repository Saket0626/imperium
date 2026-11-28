"""Start the private VANCE audio-native microphone lab on Windows."""

import argparse
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from functools import partial
from http import HTTPStatus
import json
from pathlib import Path
import secrets
import socket
from tempfile import TemporaryDirectory
from threading import Lock

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect
from websockets.sync.server import serve

from native_voice_turn import SmartTurn, WINDOW_SAMPLES
from probe_native_voice import local_model, open_session, send


ROOT = Path(__file__).resolve().parent
PAGE = ROOT / "native_voice_lab"
CAPTURE = ROOT.parent / "prototype/imperium/pilot/voice_lab/capture.js"
ASSETS = {
    "/": ("text/html; charset=utf-8", PAGE / "index.html"),
    "/voice.js": ("text/javascript; charset=utf-8", PAGE / "voice.js"),
    "/timing.js": ("text/javascript; charset=utf-8", PAGE / "timing.js"),
    "/capture.js": ("text/javascript; charset=utf-8", CAPTURE),
    "/voice.css": ("text/css; charset=utf-8", PAGE / "voice.css"),
    "/onboarding.js": ("text/javascript; charset=utf-8", PAGE / "onboarding.js"),
    "/assets/assistant-study-v3.png": ("image/png", PAGE / "assets/assistant-study-v3.png"),
    "/assets/sound-study-v2.png": ("image/png", PAGE / "assets/sound-study-v2.png"),
    "/assets/rhythm-study-v2.png": ("image/png", PAGE / "assets/rhythm-study-v2.png"),
    "/assets/listening-study.png": ("image/png", PAGE / "assets/listening-study.png"),
    "/art-credits": ("text/html; charset=utf-8", PAGE / "assets/art-credits.html"),
    "/assets/ibm-plex-sans-latin.woff2": ("font/woff2", PAGE / "assets/ibm-plex-sans-latin.woff2"),
}


def static(origin, connection, request):
    if request.path == "/session":
        return None
    if request.path not in ASSETS:
        return connection.respond(HTTPStatus.NOT_FOUND, "Page unavailable.")
    content_type, path = ASSETS[request.path]
    response = connection.respond(HTTPStatus.OK, "")
    response.body = path.read_bytes()
    del response.headers["Content-Length"]
    del response.headers["Content-Type"]
    response.headers["Content-Length"] = str(len(response.body))
    response.headers["Content-Type"] = content_type
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; connect-src 'self' {origin.replace('http:', 'ws:')}; "
        "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    return response


def check_endpoint(client, detector, check, pcm):
    try:
        complete = detector.complete(pcm)
    except Exception:
        complete = False
    with suppress(ConnectionClosed):
        send(client, "end-check", check=check, complete=complete)


def relay_input(client, model, rate, detector, pool):
    pending_samples = 0
    recent = deque(maxlen=80)
    assessment = None
    try:
        for message in client:
            if isinstance(message, bytes):
                if not 0 < len(message) <= 3200 or len(message) % 2:
                    break
                pending_samples += len(message) // 2
                if pending_samples > 21 * rate:
                    break
                if detector is not None:
                    recent.append(message)
                send(model, "input_audio_buffer.append", audio=base64.b64encode(message).decode("ascii"))
            elif message == "finish" and pending_samples:
                send(model, "response.create")
                pending_samples = 0
                recent.clear()
            elif message == "interrupt":
                send(model, "response.cancel")
            elif detector is not None and message.startswith("end-check:"):
                check = message.removeprefix("end-check:")
                if not (1 <= len(check) <= 8 and check.isascii() and check.isdecimal()):
                    break
                if recent and (assessment is None or assessment.done()):
                    pcm = b"".join(recent)[-2 * WINDOW_SAMPLES :]
                    assessment = pool.submit(check_endpoint, client, detector, check, pcm)
            else:
                break
    finally:
        model.close()


def relay_output(client, model):
    response_id = None
    for message in model:
        event = json.loads(message)
        event_type = event["type"]
        if event_type == "response.created":
            response_id = event["response"]["id"]
            send(client, "reply-start")
        elif event_type == "response.done" and event["response"]["id"] == response_id:
            response_id = None
            send(client, "reply-end", status=event["response"]["status"])
        elif event_type == "error":
            send(client, "error")
            return
        elif response_id is not None and event.get("response_id") == response_id:
            if event_type == "response.output_text.delta":
                send(client, "text", delta=event["delta"])
            elif event_type == "response.output_audio.delta":
                pcm = base64.b64decode(event["delta"], validate=True)
                if not pcm or len(pcm) % 2 or len(pcm) > 48000:
                    raise ValueError("invalid-native-audio-frame")
                client.send(pcm)


def session(port, key, token, slot, detector, client):
    try:
        presented = client.recv(timeout=4)
    except (TimeoutError, ConnectionClosed):
        return
    if not isinstance(presented, str) or not secrets.compare_digest(presented, token):
        client.close(code=1008)
        return
    if not slot.acquire(timeout=1.5):
        send(client, "busy")
        return
    try:
        with (
            connect(
                f"ws://127.0.0.1:{port}/v1/realtime",
                additional_headers={"Authorization": f"Bearer {key}"},
                open_timeout=10,
                close_timeout=1,
                max_size=262144,
                proxy=None,
            ) as model,
            ThreadPoolExecutor(1 if detector is None else 2) as pool,
        ):
            input_rate, output_rate = open_session(model)
            if input_rate != 16000:
                raise ValueError("lab-capture-requires-16-khz")
            send(client, "ready", rate=output_rate, smart_turn=detector is not None)
            forward = pool.submit(relay_input, client, model, input_rate, detector, pool)
            try:
                relay_output(client, model)
            finally:
                client.close()
                with suppress(ConnectionClosed):
                    forward.result(timeout=5)
    except (ValueError, OSError, ConnectionClosed, RuntimeError):
        with suppress(ConnectionClosed):
            send(client, "error")
    finally:
        slot.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--projector", type=Path, required=True)
    parser.add_argument("--turn-model", type=Path, help="Local Pipecat Smart Turn v3.2 CPU ONNX checkpoint")
    parser.add_argument(
        "--turn-asr", type=Path, help="Local Vosk English model for the unfinished phrase check"
    )
    args = parser.parse_args()
    if (args.turn_model is None) != (args.turn_asr is None):
        parser.error("--turn-model and --turn-asr are used together")
    detector = SmartTurn(args.turn_model, args.turn_asr) if args.turn_model is not None else None
    token = secrets.token_urlsafe(24)
    with TemporaryDirectory(prefix="vance-voice-lab-") as temporary:
        with (
            local_model(args.server, args.model, args.projector, Path(temporary) / "model.log") as (
                port,
                key,
            ),
            socket.socket() as listener,
        ):
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            with serve(
                partial(session, port, key, token, Lock(), detector),
                sock=listener,
                origins=[origin],
                process_request=partial(static, origin),
                compression=None,
                max_size=4096,
                close_timeout=1,
            ) as lab:
                print(f"{origin}/#{token}", flush=True)
                try:
                    lab.serve_forever()
                except KeyboardInterrupt:
                    pass


if __name__ == "__main__":
    main()
