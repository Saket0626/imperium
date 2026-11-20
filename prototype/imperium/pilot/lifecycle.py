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


def run_web(application, host, port, stop, *, drain_seconds=DRAIN_SECONDS, ingress=None):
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

    endpoints = [(application, host, port, 4)]
    if ingress is not None:
        ingress_app, ingress_port = ingress
        if type(ingress_port) is not int or not 1 <= ingress_port <= 65535 or ingress_port == port:
            raise ValueError("invalid-dedicated-ingress-port")
        endpoints.append((ingress_app, "127.0.0.1", ingress_port, 2))

    sockets: dict[int, wasyncore.dispatcher] = {}
    bound_sockets = []
    dispatchers = []
    try:
        for app, bind_host, bind_port, threads in endpoints:
            listen = {"host": bind_host, "port": bind_port}
            if os.name == "nt":
                # Bind exclusively before Waitress can enable SO_REUSEADDR.
                addresses = socket.getaddrinfo(bind_host, bind_port, type=socket.SOCK_STREAM)
                endpoint_sockets = []
                for family, kind, protocol, _, address in addresses:
                    bound = socket.socket(family, kind, protocol)
                    bound_sockets.append(bound)
                    endpoint_sockets.append(bound)
                    bound.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    if family == socket.AF_INET6:
                        bound.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                    bound.bind(address)
                listen = {"sockets": endpoint_sockets}
            dispatcher = ThreadedTaskDispatcher()
            dispatchers.append(dispatcher)
            dispatcher.set_thread_count(threads)
            create_server(
                app,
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
            for dispatcher in dispatchers:
                with dispatcher.lock:
                    if dispatcher.active_count or dispatcher.queue:
                        return True
            return any(
                isinstance(item, HTTPChannel) and (item.requests or item.total_outbufs_len)
                for item in tuple(sockets.values())
            )

        while pending():
            if time.monotonic() >= deadline:
                return False
            wasyncore.loop(timeout=0.1, count=1, map=sockets)
        return True
    finally:
        for dispatcher in dispatchers:
            dispatcher.shutdown(timeout=1)
        wasyncore.close_all(sockets)
        for bound in bound_sockets:
            bound.close()
