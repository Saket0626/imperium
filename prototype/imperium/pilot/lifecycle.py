"""Cooperative service shutdown, including loss of an owning supervisor."""

from contextlib import contextmanager
import os
import signal
import socket
import sys
import threading
import time


DRAIN_SECONDS = 70
CHILD_EXIT_SECONDS = 80


@contextmanager
def stop_event(*, supervised=False):
    stop, finished = threading.Event(), threading.Event()
    previous = {}
    for name in (signal.SIGINT, signal.SIGTERM):
        previous[name] = signal.signal(name, lambda *_: stop.set())

    if supervised:
        # Only the supervisor owns the pipe's write end. EOF also handles a
        # crashed supervisor; no PID lookup or inherited console is required.
        def watch_owner():
            try:
                # BufferedReader.read() holds a Python lock while blocked; a
                # startup failure could then crash interpreter finalization.
                os.read(sys.stdin.fileno(), 1)
            finally:
                stop.set()
                if not finished.wait(CHILD_EXIT_SECONDS):
                    os._exit(2)  # A wedged operation remains unverified in storage.

        threading.Thread(target=watch_owner, name="vance-owner", daemon=True).start()
    try:
        yield stop
    finally:
        finished.set()
        for name, handler in previous.items():
            signal.signal(name, handler)


def run_web(application, host, port, stop, *, drain_seconds=DRAIN_SECONDS):
    """Stop intake, flush accepted requests, then close Waitress threads/sockets.

    Waitress 3's single-socket close() does not shut down its dispatcher. Keep
    the event loop alive while requests drain so response buffers can flush.
    """
    from waitress import create_server, wasyncore
    from waitress.channel import HTTPChannel
    from waitress.server import BaseWSGIServer
    from waitress.task import ThreadedTaskDispatcher

    class DrainingChannel(HTTPChannel):
        def readable(self):
            return not stop.is_set() and super().readable()

    sockets = {}
    bound_sockets = []
    dispatcher = ThreadedTaskDispatcher()
    dispatcher.set_thread_count(4)
    try:
        listen = {"host": host, "port": port}
        if os.name == "nt":
            # Waitress normally enables SO_REUSEADDR, which on Windows allows
            # two servers to bind the same port with indeterminate routing.
            # Bind exclusively before handing sockets to Waitress.
            addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            for family, kind, protocol, _, address in addresses:
                bound = socket.socket(family, kind, protocol)
                bound_sockets.append(bound)
                bound.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                if family == socket.AF_INET6:
                    bound.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                bound.bind(address)
            listen = {"sockets": bound_sockets}
        create_server(
            application,
            **listen,
            map=sockets,
            _dispatcher=dispatcher,
            max_request_body_size=24576,
            channel_timeout=30,
        )
        listeners = [item for item in sockets.values() if isinstance(item, BaseWSGIServer)]
        for listener in listeners:
            listener.channel_class = DrainingChannel
        while not stop.is_set():
            wasyncore.loop(timeout=0.2, count=1, map=sockets)

        for listener in listeners:
            # Leave the trigger alive until requests finish writing responses.
            listener.accepting = False
            wasyncore.dispatcher.close(listener)
        deadline = time.monotonic() + drain_seconds

        def pending():
            with dispatcher.lock:
                working = bool(dispatcher.active_count or dispatcher.queue)
            return working or any(
                isinstance(item, HTTPChannel) and (item.requests or item.total_outbufs_len)
                for item in tuple(sockets.values())
            )

        while pending():
            if time.monotonic() >= deadline:
                return False
            wasyncore.loop(timeout=0.1, count=1, map=sockets)
        return True
    finally:
        dispatcher.shutdown(timeout=1)
        wasyncore.close_all(sockets)
        for bound in bound_sockets:
            bound.close()
