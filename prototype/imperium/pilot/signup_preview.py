"""A loopback-only preview of the current desktop signup project."""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
import secrets
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from .signup_workspace import WorkspaceUnavailable


STYLES = """
:root{color-scheme:light;--paper:#f7f4eb;--ink:#182c27;--line:#adb9aa;--accent:#215647}
:root.dark{color-scheme:dark;--paper:#15231f;--ink:#f4f0df;--line:#65766b;--accent:#bce9ca}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:17px/1.5 system-ui,sans-serif}
main{max-width:660px;margin:8vh auto;padding:24px}header{padding-bottom:16px;border-bottom:1px solid var(--line)}
h1{font:clamp(42px,9vw,80px)/1.04 Georgia,serif;letter-spacing:-.05em;overflow-wrap:anywhere;margin:40px 0 16px}
form{margin:28px 0;display:grid;gap:10px;max-width:430px}button,input{font:inherit;border-radius:6px;padding:11px}
input{background:transparent;color:inherit;border:1px solid var(--line)}button{background:var(--accent);color:var(--paper);border:0;cursor:pointer}
small{font-size:14px}p[role=status]{font-weight:600}
"""


class Preview:
    def __init__(self, workspace):
        self.workspace = workspace
        self.key = secrets.token_urlsafe(32)
        preview = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # Preview links and submitted names stay out of routine logs.

            def page(self, code, body):
                raw = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "same-origin")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
                self.end_headers()
                self.wfile.write(raw)

            def project(self):
                path = urlsplit(self.path).path
                match = re.fullmatch(r"/" + re.escape(preview.key) + r"/([0-9a-f]{32})/?", path)
                if self.headers.get("Host") != preview.authority or not match:
                    return None
                try:
                    return workspace.get(match[1])
                except WorkspaceUnavailable:
                    return None

            def do_GET(self):
                project = self.project()
                if project is None:
                    return self.page(404, "Preview unavailable.")
                msg = parse_qs(urlsplit(self.path).query).get("result", [""])[0]
                notice = {"registered": "Your signup is saved.", "already": "This signup was already saved.",
                          "full": "The event has reached capacity."}.get(msg, "")
                filled, cap = project["filled"], project["capacity"]
                availability = f"{filled} registered" if cap is None else f"{filled} of {cap} places filled"
                form = (f'<form method="post" action="./"><input type="hidden" name="submission" value="{uuid4().hex}">'
                        '<label for="name">Name</label><input name="name" id="name" required maxlength="80" autocomplete="off">'
                        '<button type="submit">Sign up</button></form>')
                if cap is not None and filled >= cap:
                    form = "<p>Registration is full.</p>"
                title = escape(project["title"])
                details = " · ".join(escape(project[k]) for k in ("event_date", "venue") if project[k])
                return self.page(200, f'<!doctype html><html lang="en" class="{project["theme"]}"><head>'
                                 '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                                 f'<title>{title} · VANCE</title><style>{STYLES}</style></head><body><main>'
                                 f'<header>VANCE · Private local preview</header><h1>{title}</h1><p>{details}</p><p>{availability}</p>'
                                 f'<p role="status">{notice}</p>{form}<small>Revision {project["revision"]}</small></main></body></html>')

            def do_POST(self):
                project = self.project()
                if project is None:
                    return self.page(404, "Preview unavailable.")
                if self.headers.get("Origin") != preview.origin:
                    return self.page(403, "Preview origin required.")
                if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                    return self.page(415, "Unsupported form.")
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 2048:
                        raise ValueError()
                    fields = parse_qs(self.rfile.read(size).decode("utf-8"), strict_parsing=True, max_num_fields=2)
                    result = workspace.register(project["id"], fields["submission"][0], fields["name"][0])
                except (KeyError, ValueError):
                    return self.page(400, "Check the name and reload the signup form.")
                self.send_response(303)
                self.send_header("Location", preview.url(project["id"]) + "?result=" + result)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.authority = f"127.0.0.1:{self.server.server_port}"
        self.origin = "http://" + self.authority
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def url(self, project_id):
        return f"{self.origin}/{self.key}/{project_id}/"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
