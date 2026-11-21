"""Replay actual submitted synthetic phone audio back into a signed local call."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
from threading import Event, Lock
import time

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.audio import decode_mulaw
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_voice_faults import phone
from test_pilot_bandwidth_voice import BandwidthVoiceTests, media_frame, stream_event


REPLY = "Weight matters. We can talk about the load for a while, or go through the examples one by one."
_CASES = ("echo", "quieter-echo", "overlap", "caller")
_PACKET = 160


def mixed(echo, caller, gain):
    if gain == 1 and not caller:
        return echo
    incoming = decode_mulaw(echo)
    talk = decode_mulaw(caller) if caller else []
    pcm = []
    for index, value in enumerate(incoming):
        sample = value * gain + (talk[index] if index < len(talk) else 0)
        limited = max(-32768, min(32767, round(sample)))
        pcm.extend((limited, limited))
    return phone(struct.pack("<" + "h" * len(pcm), *pcm))


def trial(model, synthesize, opening, caller, scenario):
    from websockets.exceptions import ConnectionClosed

    fixture = BandwidthVoiceTests()
    fixture.setUp()
    fixture.model.plan = {"reply": REPLY, "action": None}
    playing, stop = Event(), Event()
    guard = Lock()
    returned = bytearray()
    clears = 0
    heard_echo = 0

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
            fixture.stream_speech(lambda: OfflineRecognizer(model), synthesize) as (host, client),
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
                for _ in range(130):
                    send(silence)
                    if playing.is_set():
                        break
                assert playing.is_set(), host.report
                for _ in range(16):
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
                        if scenario in {"overlap", "caller"} and talk_offset >= 0
                        else b""
                    )
                    gain = {"quieter-echo": 0.55, "overlap": 0.35}.get(scenario, 1.0)
                    send(mixed(chunk, talk, gain))
                for _ in range(65):
                    send(silence)
                client.send(json.dumps(stream_event("stop")))
                assert host.done.wait(4), host.report
            finally:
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
        }
    finally:
        fixture.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--case", choices=_CASES, action="append")
    parser.add_argument("--repeat", choices=range(1, 4), type=int, default=1)
    args = parser.parse_args()
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    with WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        voice = {"voice_id": "sapi:Microsoft Zira Desktop"}
        opening = synthesize({"text": "How are you today?", "voice": voice}, Cancellation())
        caller = synthesize(
            {"text": "Wait. Actually, Friday this week, same time.", "voice": voice}, Cancellation()
        )
        rows = [
            trial(model, synthesize, opening, caller, case)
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
