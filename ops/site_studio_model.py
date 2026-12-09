"""Explicit on-demand local inference for the desktop site editor."""
import contextlib
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from run_shared_voice_studio import KEY_ENV, model_configuration
from imperium.pilot.model_runtime import model_health, run_model
from functools import partial
from imperium.pilot.site_author import author


@contextlib.contextmanager
def session(cancel=None):
    cancel = cancel or threading.Event()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="vance-site-model-") as state:
        config = model_configuration(state, port, 6, 4096)
        key = secrets.token_urlsafe(36)
        env = {k: v for k, v in os.environ.items() if k.upper() in
               {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LOCALAPPDATA", "USERPROFILE"}}
        env[KEY_ENV] = key
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        child = subprocess.Popen([str(python), __file__, str(port), state],
                                 stdin=subprocess.PIPE, env=env,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        finished = threading.Event()

        def watch():
            while not finished.wait(.15):
                if cancel.is_set():
                    child.stdin.close()
                    return

        monitor = threading.Thread(target=watch, daemon=True)
        monitor.start()
        try:
            deadline = time.monotonic() + 120
            while not model_health(config, environment=env)["ready"]:
                if child.poll() is not None or cancel.is_set() or time.monotonic() > deadline:
                    raise RuntimeError("The local authoring model could not start. Check the installed Qwen and llama.cpp assets.")
                time.sleep(.25)

            yield partial(author, port, key)
        finally:
            finished.set()
            monitor.join()
            child.stdin.close()
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    stop = threading.Event()

    def until_closed():
        sys.stdin.buffer.read()
        stop.set()

    threading.Thread(target=until_closed, daemon=True).start()
    raise SystemExit(run_model(model_configuration(Path(sys.argv[2]), int(sys.argv[1]), 6, 4096), stop))
