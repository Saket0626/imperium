"""Measure short-window levels for an owned process's Windows audio render stream."""

import ctypes as c
from ctypes import wintypes as w
import math
import threading
import uuid

P = c.c_void_p
U = c.c_uint32
HR = c.c_long
Q = c.c_uint64
HNS = c.c_int64
F = c.WINFUNCTYPE
RATE = 44100


def guid(text):
    return (c.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


CLIENT = guid("1cb9ad4c-dbfa-4c32-b178-c2f568a703b2")
CAPTURE = guid("c8adbd64-e71e-48a0-a4de-185c395cd317")
HANDLER = guid("41d949ab-9862-444a-80f6-c261334da5eb")
AGILE = guid("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90")
UNKNOWN = guid("00000000-0000-0000-c000-000000000046")


class Activation(c.Structure):
    _fields_ = [("kind", U), ("pid", U), ("mode", U)]


class Blob(c.Structure):
    _fields_ = [("kind", c.c_ushort), ("reserved", c.c_ushort * 3), ("size", U), ("data", P)]


class WaveFormat(c.Structure):
    _pack_ = 1
    _fields_ = [
        ("type", c.c_ushort),
        ("channels", c.c_ushort),
        ("sample_rate", U),
        ("byte_rate", U),
        ("alignment", c.c_ushort),
        ("bits", c.c_ushort),
        ("extra", c.c_ushort),
    ]


def function(dll, name, result, *args):
    proc = getattr(dll, name)
    proc.restype, proc.argtypes = result, args
    return proc


def method(obj, index, result, *types):
    table = c.cast(obj, c.POINTER(c.POINTER(P))).contents
    return F(result, P, *types)(table[index])


def invoke(obj, index, *types_and_args):
    types, args = zip(*types_and_args) if types_and_args else ((), ())
    return method(obj, index, HR, *types)(obj, *args)


def check(hr, stage):
    if hr < 0:
        raise RuntimeError(f"{stage} HRESULT 0x{hr & 0xFFFFFFFF:08x}")


process_api = c.WinDLL("kernel32")
com = c.WinDLL("ole32")
audio = c.WinDLL("Mmdevapi")
qpc = function(process_api, "QueryPerformanceCounter", w.BOOL, c.POINTER(HNS))
frequency = HNS()
assert function(process_api, "QueryPerformanceFrequency", w.BOOL, c.POINTER(HNS))(c.byref(frequency))


def clock_ms():
    counter = HNS()
    if not qpc(c.byref(counter)):
        raise RuntimeError("qpc unavailable")
    return counter.value * 1000 / frequency.value


def activate(pid):
    signal = threading.Event()
    refs = 1
    status = HR()
    pc = P()

    @F(U, P)
    def add_ref(_):
        nonlocal refs
        refs += 1
        return refs

    @F(U, P)
    def release(_):
        nonlocal refs
        refs -= 1
        return refs

    @F(HR, P, P, c.POINTER(P))
    def query_interface(this, iid, result):
        if c.string_at(iid, 16) in {bytes(UNKNOWN), bytes(HANDLER), bytes(AGILE)}:
            result[0] = this
            add_ref(this)
            return 0
        result[0] = None
        return -2147467262

    @F(HR, P, P)
    def completed(_, op):
        nonlocal status
        status_call = invoke(op, 3, (c.POINTER(HR), c.byref(status)), (c.POINTER(P), c.byref(pc)))
        if status_call < 0:
            status = HR(status_call)
        signal.set()
        return 0

    callbacks = (query_interface, add_ref, release, completed)
    vtable = (P * len(callbacks))(*(c.cast(fn, P) for fn in callbacks))
    completion = c.cast(c.pointer(c.cast(vtable, P)), P)
    params = Activation(1, pid, 0)
    blob = Blob(65, (c.c_ushort * 3)(), c.sizeof(params), c.addressof(params))
    async_op = P()
    activate_async = function(audio, "ActivateAudioInterfaceAsync", HR, w.LPCWSTR, P, P, P, c.POINTER(P))
    check(
        activate_async(
            "VAD\\Process_Loopback", c.byref(CLIENT), c.byref(blob), completion, c.byref(async_op)
        ),
        "request",
    )
    if not signal.wait(5):
        # Abort the probe process so native code cannot call an expired ctypes callback.
        import os

        os._exit(14)
    method(async_op, 2, U)(async_op)
    check(status.value, "activate")
    return pc, (callbacks, vtable, completion, params, blob)


def measure(pid, ready, stop, result, *, stereo_levels=False):
    """Retain only timestamped audio levels. This process never reads a microphone."""
    client, capture, event = P(), P(), None
    initialized = started = False
    packets = result.setdefault("packets", [])
    try:
        check(function(com, "CoInitializeEx", HR, P, U)(None, 0), "COM")
        initialized = True
        # Retain the ctypes callback and its activation parameters for the stream lifetime.
        client, _activation_keepalive = activate(pid)
        wave = WaveFormat(1, 2, RATE, RATE * 4, 4, 16, 0)
        check(
            invoke(client, 3, (U, 0), (U, 0x80060000), (HNS, 0), (HNS, 0), (P, c.byref(wave)), (P, None)),
            "initialize",
        )
        check(invoke(client, 14, (P, c.byref(CAPTURE)), (c.POINTER(P), c.byref(capture))), "capture-service")
        event = function(process_api, "CreateEventW", w.HANDLE, P, w.BOOL, w.BOOL, w.LPCWSTR)(
            None, False, False, None
        )
        if not event:
            raise RuntimeError("event unavailable")
        check(invoke(client, 13, (w.HANDLE, event)), "sample-event")
        check(invoke(client, 10), "start")
        started = True
        result["started_ms"] = clock_ms()
        ready.set()
        wait = function(process_api, "WaitForSingleObject", U, w.HANDLE, U)
        next_packet = method(capture, 5, HR, c.POINTER(U))
        get_packet = method(
            capture, 3, HR, c.POINTER(P), c.POINTER(U), c.POINTER(U), c.POINTER(Q), c.POINTER(Q)
        )
        release_packet = method(capture, 4, HR, U)
        pending, data, frames, flags, position, timestamp = U(), P(), U(), U(), Q(), Q()
        while not stop.is_set():
            wait(event, 50)
            while not stop.is_set():
                check(next_packet(capture, c.byref(pending)), "next")
                if not pending.value:
                    break
                check(
                    get_packet(
                        capture,
                        c.byref(data),
                        c.byref(frames),
                        c.byref(flags),
                        c.byref(position),
                        c.byref(timestamp),
                    ),
                    "buffer",
                )
                n = frames.value
                try:
                    if not n:
                        break
                    levels: tuple[float, ...]
                    if flags.value & 2:
                        levels = (0.0, 0.0)
                    else:
                        address = data.value
                        if address is None:
                            raise RuntimeError("non-silent render packet has no data")
                        samples = (c.c_short * (2 * n)).from_address(address)
                        if stereo_levels:
                            levels = tuple(
                                math.sqrt(sum(samples[index] ** 2 for index in range(channel, 2 * n, 2)) / n)
                                for channel in range(2)
                            )
                        else:
                            levels = (
                                math.sqrt(sum(x * x for x in samples) / len(samples)),
                                max(map(abs, samples)),
                            )
                    packets.append((timestamp.value / 10000, n, flags.value, *levels))
                finally:
                    if n:
                        check(release_packet(capture, n), "release")
    except Exception as exc:
        result["error"] = str(exc)
    finally:
        ready.set()
        if started:
            result["stop_hr"] = invoke(client, 11)
        for obj in (capture, client):
            if obj:
                method(obj, 2, U)(obj)
        if event:
            function(process_api, "CloseHandle", w.BOOL, w.HANDLE)(event)
        if initialized:
            function(com, "CoUninitialize", None)()
