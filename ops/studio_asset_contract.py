"""Static asset contract derived from the exact production route table."""

import ast
from html.parser import HTMLParser
from urllib.parse import urlsplit


class ResourceLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.resources = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"script", "img", "source", "audio", "video"}:
            if values.get("src"):
                self.resources.append(values["src"])
        elif tag == "link" and values.get("href"):
            self.resources.append(values["href"])


def static_asset_paths(source):
    pilot = source / "prototype/imperium/pilot"
    lab = ast.parse((pilot / "local_voice.py").read_text(encoding="utf-8-sig"))
    target = next(
        node for node in lab.body if isinstance(node, ast.ClassDef) and node.name == "BrowserVoiceLab"
    )
    method = next(
        node for node in target.body if isinstance(node, ast.FunctionDef) and node.name == "request"
    )
    declarations = [
        node.value
        for node in ast.walk(method)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "assets" for t in node.targets)
    ]
    assert len(declarations) == 1 and isinstance(declarations[0], ast.Dict)
    literal = declarations[0]
    keys = [ast.literal_eval(node) for node in literal.keys]
    assert len(keys) == len(set(keys)), "duplicate static asset routes"
    assets = ast.literal_eval(literal)
    seen = set()
    for route, (relative, mime) in assets.items():
        assert route.startswith("/") and not urlsplit(route).query
        file = pilot / "voice_lab" / relative
        assert file.resolve().is_relative_to((pilot / "voice_lab").resolve()) and file.is_file(), route
        assert relative not in seen, f"duplicate backing path: {relative}"
        seen.add(relative)
        extension = file.suffix
        expected = {
            ".js": "text/javascript",
            ".css": "text/css",
            ".html": "text/html",
            ".jpg": "image/jpeg",
            ".woff2": "font/woff2",
        }[extension]
        assert mime.startswith(expected), (route, mime)
    linked = ResourceLinks()
    linked.feed((pilot / "voice_lab/index.html").read_text(encoding="utf-8-sig"))
    for href in linked.resources:
        parsed = urlsplit(href)
        assert not parsed.scheme and not parsed.netloc and href in assets, f"unserved resource: {href}"
    return {"routes": assets, "html_resources": sorted(set(linked.resources))}
