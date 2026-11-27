"""Actual local Vosk startup probe: ephemeral journal, no providers or model reasoning."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import ctypes
import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from vosk import Model, SetLogLevel
from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab, OfflineRecognizer
from imperium.pilot.store import Store


class NoReasoning:
    def respond(self, **_):
        raise AssertionError("No model reasoning in startup probe")


@contextmanager
def contention(workers):
    """Constrain only this disposable probe and its busy children to one logical CPU."""
    if not workers:
        yield []
        return
    if sys.platform != "win32" or not 1 <= workers <= 16:
        raise ValueError("Windows contention probe supports 1-16 workers")
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    proc = kernel.GetCurrentProcess()
    process_mask, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
    if not kernel.GetProcessAffinityMask(
        ctypes.c_void_p(proc), ctypes.byref(process_mask), ctypes.byref(system_mask)
    ):
        raise RuntimeError("affinity-unavailable")
    mask = 1 << (process_mask.value.bit_length() - 1)
    if not kernel.SetProcessAffinityMask(ctypes.c_void_p(proc), ctypes.c_size_t(mask)):
        raise RuntimeError("affinity-unavailable")
    children = []
    try:
        for _ in range(workers):
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    "import time; print('ready',flush=True); end=time.monotonic()+25\nwhile time.monotonic()<end: pass",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            children.append(child)
        ready = Queue()
        for child in children:
            threading.Thread(
                target=lambda child=child: ready.put(child.stdout.readline().strip()), daemon=True
            ).start()
        deadline = time.monotonic() + 20
        for _ in children:
            if ready.get(timeout=max(0.01, deadline - time.monotonic())) != "ready":
                raise RuntimeError("contention-worker-start")
        yield children
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            child.wait(timeout=5)
            child.stdout.close()
        kernel.SetProcessAffinityMask(ctypes.c_void_p(proc), ctypes.c_size_t(process_mask.value))


def run_case(model, name, *, workers=0, delay=0.0):
    result = {"case": name, "contending_processes_one_cpu": workers, "injected_feed_delay_seconds": delay}
    original_prepare, original_feed = OfflineRecognizer.prepare, OfflineRecognizer.feed
    first = True

    def prepare(recognizer, *args, **kwargs):
        wall, cpu = time.perf_counter(), time.thread_time()
        try:
            output = original_prepare(recognizer, *args, **kwargs)
            result["native_preparation"] = "returned"
            return output
        except Exception as error:
            result["native_preparation"] = (
                "legacy-wall-deadline"
                if type(error) is ValueError and str(error) == "local-voice-recognition-prepare"
                else "redacted-failure"
            )
            raise
        finally:
            result["native_prepare_wall_ms"] = round((time.perf_counter() - wall) * 1000, 1)
            result["native_prepare_thread_cpu_ms"] = round((time.thread_time() - cpu) * 1000, 1)

    def feed(recognizer, pcm):
        nonlocal first
        output = original_feed(recognizer, pcm)
        if first and delay:
            first = False
            time.sleep(delay)
        return output

    with TemporaryDirectory(prefix="vance-native-asr-probe-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = Pilot(store, reasoner=NoReasoning(), sms_adapter=None, daily_model_calls=1)
        lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=60, model=model)
        with ExitStack() as stack:
            stack.enter_context(patch.object(OfflineRecognizer, "prepare", prepare))
            stack.enter_context(patch.object(OfflineRecognizer, "feed", feed))
            server = stack.enter_context(
                serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2)
            )
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with contention(workers) as children:
                    result["live_contenders_before_connect"] = sum(child.poll() is None for child in children)
                    with connect(
                        f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None, open_timeout=25
                    ) as ws:
                        started = time.perf_counter()
                        ws.send(json.dumps({"token": lab.token}))
                        readiness = None
                        text_started = None
                        while "terminal" not in result or "local_text_control" not in result:
                            event = json.loads(ws.recv(timeout=40))
                            if event["type"] == "ready":
                                readiness = event["recognition"]
                                result["auth_ready_ms"] = round((time.perf_counter() - started) * 1000, 1)
                                result["initial_state"] = readiness["state"]
                                result["live_contenders_at_auth"] = sum(
                                    child.poll() is None for child in children
                                )
                                text_started = time.perf_counter()
                                ws.send(json.dumps({"type": "text", "text": "What time is it?"}))
                            elif event["type"] == "recognition-state":
                                readiness = {
                                    key: event[key]
                                    for key in ("state", "elapsed_ms", "reason")
                                    if key in event
                                }
                            elif event["type"] == "reply":
                                result["local_text_control"] = "Central" in event.get("text", "")
                                result["text_reply_ms"] = round(
                                    (time.perf_counter() - text_started) * 1000, 1
                                )
                                result["text_reply_before_recognition_terminal"] = "terminal" not in result
                            if readiness and readiness["state"] != "preparing" and "terminal" not in result:
                                result["terminal"] = readiness
                                result["auth_to_terminal_ms"] = round(
                                    (time.perf_counter() - started) * 1000, 1
                                )
                                result["live_contenders_at_terminal"] = sum(
                                    child.poll() is None for child in children
                                )
                result["clean_idle"] = lab.idle.wait(10)
                result["decoder_done"] = lab.recognition.done.is_set()
                snap = lab.recognition.snapshot()
                result["recognition_snapshot"] = {
                    key: snap.get(key)
                    for key in (
                        "preparation_state",
                        "preparation_ms",
                        "preparation_reason",
                        "failure",
                        "offered",
                        "decoded",
                    )
                }
                with store.read_db() as db:
                    result["external_tasks"] = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
            finally:
                server.shutdown()
                thread.join(5)
                pilot.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--contention-workers", type=int, default=12)
    parser.add_argument("--delay", type=float, default=5.25)
    parser.add_argument("--baseline-runs", type=int, default=3)
    args = parser.parse_args()
    if (
        not 1 <= args.baseline_runs <= 5
        or not 0 <= args.contention_workers <= 16
        or not 0 <= args.delay <= 30
    ):
        parser.error("bounded probe parameters required")
    SetLogLevel(-1)
    start = time.perf_counter()
    model = Model(str(args.model.resolve(strict=True)))
    report = {
        "native_model_load_ms": round((time.perf_counter() - start) * 1000, 1),
        "cases": [],
        "provider_calls": 0,
        "spend": 0,
    }
    for n in range(args.baseline_runs):
        report["cases"].append(run_case(model, f"baseline-{n + 1}"))
    if args.contention_workers:
        report["cases"].append(run_case(model, "one-core-contention", workers=args.contention_workers))
    if args.delay:
        report["cases"].append(run_case(model, "native-prepare-scheduled-delay", delay=args.delay))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
