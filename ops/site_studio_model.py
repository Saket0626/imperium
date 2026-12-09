"""Explicit on-demand local inference for the desktop site editor."""
import contextlib
import http.client
import json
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
from site_studio_design import LAYOUTS

SCHEMA = """A site is a JSON object with these keys:
title (short name), intro (one sentence), theme ('paper', 'forest', or 'ink'),
budget (whole US dollars, 0 if unspecified), sections (1 to 5 entries).
For a new site choose layout: 'Sleeve' for a visual feature or music project, 'Index'
for a browsable reference or inventory, 'Editorial' for a reading guide.
On edits omit layout unless the user requests a layout change.
Each section has kind ('guide', 'checklist', or 'faq'), title, and items.
Each item has title and body (short actionable sentences). Use 1 to 5 items per section.
Only use the specified keys. Write original, concrete copy. Honor exact names and amounts.
The renderer automatically supplies filtering, selection, and totals for an attached catalog.
Do not invent products, external links, contacts or completed external work."""
CREATE = "Author an original website for the supplied brief. Return only the site JSON. " + SCHEMA
EDIT = """You are revising an existing site. Return a sparse JSON object containing ONLY the
top-level fields the editor requested to change. Preserve all other fields by omitting them.
If editing sections, include the complete revised sections array. """ + SCHEMA


def response_format(revision):
    def record(fields, required):
        return {"type":"object", "properties":fields, "required":required, "additionalProperties":False}

    text = {"type":"string"}
    item = record({"title":text, "body":text}, ["title","body"])
    section = record({"kind":{"enum":["guide","checklist","faq"]}, "title":text,
                      "items":{"type":"array", "minItems":1, "maxItems":5, "items":item}},
                     ["kind","title","items"])
    fields = {"title":text, "intro":text, "theme":{"enum":["paper","forest","ink"]},
              "layout":{"enum":list(LAYOUTS)}, "budget":{"type":"integer", "minimum":0, "maximum":10000000},
              "sections":{"type":"array", "minItems":1, "maxItems":5, "items":section}}
    schema = record(fields, [] if revision else list(fields))
    return {"type":"json_schema","json_schema":{"name":"site_revision" if revision else "site",
                                                "strict":True, "schema":schema}}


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

            def author(brief, current=None):
                if not brief.strip() or len(brief) > 3000:
                    raise ValueError("Enter a brief between 1 and 3,000 characters.")
                payload = {"model": "vance-local", "temperature": .2, "max_tokens": 1800,
                           "response_format": response_format(current is not None),
                           "messages": [{"role": "system", "content": EDIT if current else CREATE},
                                        {"role": "user", "content": json.dumps(
                                            {"brief": brief, "current": current}, ensure_ascii=False)}]}
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=240)
                try:
                    conn.request("POST", "/v1/chat/completions", json.dumps(payload),
                                 {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
                    response = conn.getresponse()
                    if response.status != 200:
                        raise RuntimeError(f"Local model returned HTTP {response.status}.")
                    choice = json.loads(response.read(100000))["choices"][0]
                    if choice["finish_reason"] != "stop":
                        raise ValueError("The model returned an incomplete design.")
                    return json.loads(choice["message"]["content"])
                finally:
                    conn.close()
            yield author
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
