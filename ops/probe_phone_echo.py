"""Replay actual submitted synthetic phone audio back into a signed local call."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
from pathlib import Path
import struct
from threading import Event, Lock
import time
from unittest.mock import patch

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.audio import decode_mulaw
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases
from test_pilot_bandwidth_voice import BandwidthVoiceTests, media_frame, stream_event


REPLY = "Weight matters. We can talk about the load for a while, or go through the examples one by one."
_CASES = ("echo", "quieter-echo", "overlap", "caller")
_CLIPPED_CASES = ("clipped-echo", "clipped-overlap")
_PACKET = 160


def mixed(echo, caller, gain, *, clipped=False):
    if gain == 1 and not caller and not clipped:
        return echo
    incoming = decode_mulaw(echo)
    talk = decode_mulaw(caller) if caller else []
    pcm = []
    for index, value in enumerate(incoming):
        echo_sample = value * gain
        if clipped:
            echo_sample = max(-1250, min(1250, echo_sample))
        sample = echo_sample + (talk[index] if index < len(talk) else 0)
        limited = max(-32768, min(32767, round(sample)))
        pcm.extend((limited, limited))
    return phone(struct.pack("<" + "h" * len(pcm), *pcm))


def trial(model, synthesize, opening, caller, scenario, *, backchannel=None):
    from websockets.exceptions import ConnectionClosed

    fixture = BandwidthVoiceTests()
    fixture.setUp()
    fixture.model.plan = {"reply": REPLY, "action": None}
    playing, stop = Event(), Event()
    rendered, release = Event(), Event()
    guard = Lock()
    returned = bytearray()
    clears = 0
    heard_echo = 0
    receive_frame = bandwidth_speech_host._Call.receive

    def release_at_speech(call, frame):
        receive_frame(call, frame)
        if rendered.is_set() and call.capture is not None and call.capture.watch:
            release.set()

    def render(reply, token):
        audio = synthesize(reply, token)
        if backchannel and not rendered.is_set():
            rendered.set()
            if not release.wait(6):
                raise TimeoutError("fixture-backchannel-onset-timeout")
        return audio

    def listen(client):
        nonlocal clears
        while not stop.is_set():
            try:
                event = json.loads(client.recv(timeout=0.1))
            except TimeoutError:
                continue
            except ConnectionClosed:
                return
            if event["eventType"] == "playAudio" and not clears:
                packet = base64.b64decode(event["media"]["payload"], validate=True)
                with guard:
                    returned.extend(packet)
                playing.set()
            elif event["eventType"] == "clear":
                clears += 1

    try:
        with (
            patch.object(bandwidth_speech_host._Call, "receive", release_at_speech)
            if backchannel
            else nullcontext(),
            fixture.stream_speech(lambda: OfflineRecognizer(model), render) as (host, client),
            ThreadPoolExecutor(1) as pool,
        ):
            base = time.monotonic()
            sequence = 0
            silence = b"\xff" * _PACKET

            def send(packet):
                nonlocal sequence
                sequence += 1
                client.send(media_frame(sequence, packet))
                time.sleep(max(0.0, base + sequence / 50 - time.monotonic()))

            reader = pool.submit(listen, client)
            try:
                wave = silence * 18 + opening
                wave += b"\xff" * (-len(wave) % _PACKET)
                for offset in range(0, len(wave), _PACKET):
                    send(wave[offset : offset + _PACKET])
                if backchannel:
                    for _ in range(130):
                        send(silence)
                        if rendered.is_set():
                            break
                    assert rendered.is_set(), host.report
                    for offset in range(0, len(backchannel), _PACKET):
                        send(backchannel[offset : offset + _PACKET])
                for _ in range(130):
                    send(silence)
                    if playing.is_set():
                        break
                assert playing.is_set(), host.report
                for _ in range(4 if backchannel else 16):
                    send(silence)
                source = 0
                for index in range(max(100, 20 + (len(caller) + _PACKET - 1) // _PACKET)):
                    with guard:
                        chunk = bytes(returned[source : source + _PACKET])
                    if scenario != "caller" and len(chunk) == _PACKET and not clears:
                        source += _PACKET
                        heard_echo += _PACKET
                    else:
                        chunk = silence
                    talk_offset = (index - 20) * _PACKET
                    talk = (
                        caller[talk_offset : talk_offset + _PACKET]
                        if scenario in {"overlap", "clipped-overlap", "caller"} and talk_offset >= 0
                        else b""
                    )
                    gain = {"quieter-echo": 0.55, "overlap": 0.35}.get(scenario, 1.0)
                    send(mixed(chunk, talk, gain, clipped=scenario in _CLIPPED_CASES))
                for _ in range(65):
                    send(silence)
                client.send(json.dumps(stream_event("stop")))
                assert host.done.wait(4), host.report
            finally:
                release.set()
                stop.set()
                reader.result(timeout=4)
        assert host.report["outcome"] == "carrier-stop", host.report
        assert not fixture.actions() and not fixture.payloads
        with fixture.store.db() as db:
            turns = db.execute("SELECT role,content FROM messages ORDER BY id").fetchall()
        assert all(row["role"] == "user" for row in turns)
        return {
            "case": scenario,
            "clears": clears,
            "input_echo_samples": heard_echo,
            "owner_turns": [row["content"] for row in turns],
            "echo": host.report.get("echo"),
            "interruptions": host.report["interruptions"],
            "released_after_backchannel": host.report["timing"][0].get("released_after_backchannel", False),
            "yielded_after_backchannel": host.report["timing"][0].get("yielded_after_backchannel", False),
        }
    finally:
        fixture.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--case", choices=_CASES + _CLIPPED_CASES, action="append")
    parser.add_argument("--held-backchannel", type=Path, help="Synthetic waveform manifest for a held reply")
    parser.add_argument("--repeat", choices=range(1, 4), type=int, default=1)
    args = parser.parse_args()
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    backchannel = None
    if args.held_backchannel:
        backchannel = next(
            phone(data) for case, data in load_cases(args.held_backchannel) if case["case"] == "backchannel"
        )
        # Let returned audio start as soon as the held reply is actually playing.
        # Keep a whole number of frames without the archived quiet tail.
        from probe_bandwidth_interruptions import voiced_extent

        _, end = voiced_extent(backchannel)
        backchannel = backchannel[:end]
    with WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        voice = {"voice_id": "sapi:Microsoft Zira Desktop"}
        opening = synthesize({"text": "How are you today?", "voice": voice}, Cancellation())
        caller = synthesize(
            {"text": "Wait. Actually, Friday this week, same time.", "voice": voice}, Cancellation()
        )
        rows = [
            trial(model, synthesize, opening, caller, case, backchannel=backchannel)
            for _ in range(args.repeat)
            for case in (args.case or _CASES)
        ]
    print(
        json.dumps(
            {
                "source": "wheel" if ".whl" in bandwidth_speech_host.__file__ else "source",
                "trials": rows,
                "real_provider_requests": 0,
                "spending_usd": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
