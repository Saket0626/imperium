"""Actual authenticated local WebSocket transport for incremental phone synthesis.

This is a disposable transport experiment, not the production call host or a
carrier/handset. The client receives the real production media event format;
no user microphone, ASR, provider or work action is used.
"""

from __future__ import annotations

import argparse
import audioop
import base64
import hashlib
import json
from pathlib import Path
from threading import Event, Thread
import time
from xml.etree import ElementTree as ET

from websockets.protocol import State
from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.bandwidth_media import BandwidthMediaOffer, BandwidthMediaError
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.phone_output import PhoneOutputQueue
from probe_phone_stream_conversion import ObservedSpeech, PHRASES
import run_shared_voice_studio as studio

ACCOUNT, CALL = "1234567", "c-fixture-incremental-local"
START = {
    "eventType": "start",
    "metadata": {
        "accountId": ACCOUNT,
        "callId": CALL,
        "streamId": "s-fixture-incremental-local",
        "streamName": "vance-owner",
        "tracks": [{"name": "inbound", "mediaFormat": {"encoding": "PCMU", "sampleRate": 8000}}],
    },
}


def round_ms(start):
    return round((time.perf_counter() - start) * 1000, 3)


def play(stream, renderer, phrase, cancel, *, start):
    """Serial fixture socket owner; exactly one held packet and two queued."""
    generation = stream.generation
    renderer.reset()
    source = PhoneOutputQueue(renderer, phrase, generation=generation)
    submitted = bytearray()
    pending = None
    first = None
    deadline = time.monotonic() + 15
    try:
        while time.monotonic() < deadline:
            if cancel.is_set():
                stream.interrupt()
                assert source.retire() and source.take(generation) is None
                assert stream.generation != generation and not stream.play(generation, b"\xff")
                return {
                    "retired": True,
                    "submitted_samples": len(submitted),
                    "first_submission_ms": first,
                    "stale_packet_refused": True,
                    "source_reaped": True,
                }
            stream.require_live()
            if source.state(generation) == "failed":
                stream.interrupt()
                raise AssertionError("partial fixture render failed")
            if pending is None:
                pending = source.take(generation)
            if pending is None:
                state = source.state(generation)
                if state == "render-drained":
                    expected = audioop.lin2ulaw(
                        audioop.ratecv(bytes(renderer.raw), 2, 1, 24000, 8000, None)[0], 2
                    )
                    assert bytes(submitted) == expected
                    return {
                        "retired": False,
                        "submitted_samples": len(submitted),
                        "first_submission_ms": first,
                        "full_source_available_ms": renderer.source_complete,
                        "source_byte_match": True,
                        "submitted_sha256": hashlib.sha256(submitted).hexdigest(),
                    }
            elif stream.estimated_playback_end <= time.monotonic() + 0.04:
                assert pending.generation == generation and pending.start_sample == len(submitted)
                if stream.play(generation, pending.audio):
                    if first is None:
                        first = round_ms(start)
                    submitted.extend(pending.audio)
                    pending = None
            time.sleep(0.004)
        raise AssertionError("fixture stream deadline")
    finally:
        assert source.retire()


def run_call(renderer, *, interrupt):
    grant = Event()
    grant.set()
    offer = BandwidthMediaOffer("wss://fixture.example.test", ACCOUNT, CALL, authorized=grant.is_set)
    attributes = ET.fromstring(offer.bxml()).find("StartStream").attrib
    auth = (
        "Basic "
        + base64.b64encode(
            (attributes["destinationUsername"] + ":" + attributes["destinationPassword"]).encode()
        ).decode()
    )
    cancelled, done = Event(), Event()
    report = {"interrupt": interrupt}
    failures = []

    def handle(socket):
        try:
            stream = offer.open(
                socket.request.path,
                socket.request.headers.get("Authorization"),
                socket.send,
                transport_open=lambda: socket.state is State.OPEN,
            )
            stream.receive(socket.recv(timeout=3))
            assert stream.active()
            start = time.perf_counter()
            report["initial"] = play(stream, renderer, PHRASES["company"], cancelled, start=start)
            if interrupt:
                assert report["initial"]["retired"]
                report["replacement"] = play(stream, renderer, "Ready.", Event(), start=time.perf_counter())
            # Correctly distinguishes a submitted result from physical hearing.
            stream.close()
        except BaseException as exc:
            failures.append(exc)
        finally:
            done.set()

    server = serve(handle, "127.0.0.1", 0, max_size=4096, max_queue=8)
    port = server.socket.getsockname()[1]
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    before, after = bytearray(), bytearray()
    clear_count = 0
    first = None
    clear_ms = None
    cancel_started = None
    try:
        with connect(
            f"ws://127.0.0.1:{port}{offer.path}",
            additional_headers={"Authorization": auth},
            open_timeout=3,
            close_timeout=1,
        ) as client:
            start = time.perf_counter()
            client.send(json.dumps(START))
            deadline = time.monotonic() + 18
            while time.monotonic() < deadline:
                try:
                    raw = client.recv(timeout=0.1)
                except TimeoutError:
                    if done.is_set():
                        break
                    continue
                except Exception:
                    if done.is_set():
                        break
                    raise
                msg = json.loads(raw)
                if msg["eventType"] == "clear":
                    clear_count += 1
                    assert interrupt and cancel_started is not None
                    clear_ms = round_ms(cancel_started)
                    continue
                assert msg["eventType"] == "playAudio" and msg["media"]["contentType"] == "audio/pcmu"
                data = base64.b64decode(msg["media"]["payload"], validate=True)
                assert 1 <= len(data) <= 320
                if clear_count:
                    after.extend(data)
                else:
                    before.extend(data)
                if first is None:
                    first = round_ms(start)
                    if interrupt:
                        cancel_started = time.perf_counter()
                        cancelled.set()
            assert done.wait(2)
        if failures:
            raise failures[0]
        expected = report["replacement"] if interrupt else report["initial"]
        actual = bytes(after if interrupt else before)
        assert expected["submitted_sha256"] == hashlib.sha256(actual).hexdigest()
        assert len(actual) == expected["submitted_samples"] and clear_count == int(interrupt)
        if interrupt:
            assert len(before) == report["initial"]["submitted_samples"]
        report.update(
            client_first_packet_ms=first,
            clear_count=clear_count,
            fixture_cancel_to_clear_ms=clear_ms,
            received_byte_match=True,
            physical_hearing=False,
        )
        try:
            offer.open(offer.path, auth, lambda _: None)
        except BandwidthMediaError as exc:
            assert str(exc) == "bandwidth-media-offer-unavailable"
        else:
            raise AssertionError("offer was reusable")
        report["offer_reuse_refused"] = True
    finally:
        cancelled.set()
        grant.clear()
        server.shutdown()
        worker.join(3)
        report["socket_cleanup"] = studio.confirm_port_cleanup({"fixture": port})
        assert not worker.is_alive() and report["socket_cleanup"]["closed"]
    return report


def run(output):
    output = output.resolve()
    if not output.is_relative_to(studio.PRIVATE.resolve()):
        raise ValueError("private-output-required")
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "actual_provider_calls": 0,
        "physical_hearing": False,
        "native_phone_host": False,
        "cases": [],
    }
    stop = Event()
    port = studio.ports(1)[0]
    child = lifetime = None
    try:
        studio.validate_pocket(stop)
        lifetime = WindowsLifetime()
        child = studio.start_process(
            [
                str(studio.POCKET_EXE),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--config",
                str(studio.POCKET_CONFIG),
                "--default-voice",
                str(studio.POCKET_VOICE),
            ],
            studio.isolated_environment(),
        )
        studio.wait_until(lambda: studio.pocket_health(port), [child], stop, 45, "local-speech-not-ready")
        renderer = ObservedSpeech(port)
        renderer.reset()
        list(renderer.phone_chunks("Ready.", current=lambda: True))
        for interrupt in (False, True):
            report["cases"].append(run_call(renderer, interrupt=interrupt))
        report["complete"] = len(report["cases"]) == 2
    finally:
        studio.stop_process(child)
        if lifetime is not None:
            lifetime.close()
        report["native_cleanup"] = studio.confirm_port_cleanup(
            {"speech": port if child is not None else None}
        )
        report["owned_child_reaped"] = child is None or child.poll() is not None
        report["complete"] = (
            report["complete"] and report["native_cleanup"]["closed"] and report["owned_child_reaped"]
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]
    print(
        json.dumps(
            {
                "complete": True,
                "cases": [
                    {
                        k: c[k]
                        for k in (
                            "interrupt",
                            "client_first_packet_ms",
                            "clear_count",
                            "fixture_cancel_to_clear_ms",
                            "received_byte_match",
                        )
                    }
                    for c in report["cases"]
                ],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
