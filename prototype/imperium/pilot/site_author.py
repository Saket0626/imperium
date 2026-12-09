"""Schema-constrained authoring on the already selected local server."""

import http.client
import json
import socket
from .site_studio_design import LAYOUTS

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
EDIT = (
    """You are revising an existing site. Return a sparse JSON object containing ONLY the
top-level fields the editor requested to change. Preserve all other fields by omitting them.
If editing sections, include the complete revised sections array. """
    + SCHEMA
)


def response_format(revision):
    def record(fields, required):
        return {"type": "object", "properties": fields, "required": required, "additionalProperties": False}

    text = {"type": "string"}
    item = record({"title": text, "body": text}, ["title", "body"])
    section = record(
        {
            "kind": {"enum": ["guide", "checklist", "faq"]},
            "title": text,
            "items": {"type": "array", "minItems": 1, "maxItems": 5, "items": item},
        },
        ["kind", "title", "items"],
    )
    fields = {
        "title": text,
        "intro": text,
        "theme": {"enum": ["paper", "forest", "ink"]},
        "layout": {"enum": list(LAYOUTS)},
        "budget": {"type": "integer", "minimum": 0, "maximum": 10000000},
        "sections": {"type": "array", "minItems": 1, "maxItems": 5, "items": section},
    }
    schema = record(fields, [] if revision else list(fields))
    return {
        "type": "json_schema",
        "json_schema": {"name": "site_revision" if revision else "site", "strict": True, "schema": schema},
    }


def author(port, key, brief, current=None, *, cancellation=None):
    if not brief.strip() or len(brief) > 3000:
        raise ValueError("Enter a brief between 1 and 3,000 characters.")
    payload = {
        "model": "vance-local",
        "temperature": 0.2,
        "max_tokens": 1800,
        "response_format": response_format(current is not None),
        "messages": [
            {"role": "system", "content": EDIT if current else CREATE},
            {"role": "user", "content": json.dumps({"brief": brief, "current": current}, ensure_ascii=False)},
        ],
    }
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=240)
    try:
        if cancellation:
            cancellation.check()
            conn.connect()
            transport = conn.sock

            def interrupt():
                try:
                    transport.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

            cancellation.bind(interrupt)
            cancellation.check()
        conn.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(payload),
            {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local model returned HTTP {response.status}.")
        choice = json.loads(response.read(100000))["choices"][0]
        if choice["finish_reason"] != "stop":
            raise ValueError("The model returned an incomplete design.")
        result = json.loads(choice["message"]["content"])
        if not isinstance(result, dict):
            raise ValueError("The local model returned an invalid page.")
        return result
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("The local model returned an invalid page.") from error
    finally:
        if cancellation:
            cancellation.bind(None)
        conn.close()
