"""Exact literal owner proof for one previously admitted Notion page."""

import re

from .contracts import ProviderError
from .notion_provider import PAGE_READ, _UUID_PATTERN, page_id


# The UUID must be a standalone literal, not a URL/path or arbitrary hex
# inside a token. Require an explicit page ID reference; no provider/model
# supplied IDs or page title resolution.
_ID = re.compile(
    rf"(?<![\w/@.:-])(?:{_UUID_PATTERN}|[0-9a-fA-F]{{32}})(?![\w/@:-]|\.[\w.])",
    re.ASCII,
)
_PAGE = re.compile(r"\bpage\s+(?:id\b\s*[:=#]?\s*)?[\x22'\x60]?$", re.IGNORECASE | re.ASCII)


def page_literals(text):
    if type(text) is not str:
        return ()
    ids = []
    referenced = False
    for match in _ID.finditer(text):
        try:
            ids.append(page_id(match[0], argument=True))
        except ProviderError:
            return ()
        referenced |= bool(_PAGE.search(text[: match.start()]))
    return tuple(dict.fromkeys(ids)) if referenced else ()


def exact_arguments(text, operation):
    ids = page_literals(text)
    if operation != PAGE_READ or len(ids) != 1:
        return None
    return {"page_id": ids[0]}


def matches_admitted_page(grant, selected):
    return grant is not None and selected in getattr(grant, "page_ids", ())


def mask_literals(text):
    return _ID.sub(" ", text)


def canonical_arguments(operation, args):
    return {"page_id": page_id(args["page_id"], argument=True)}


def matches_admitted(grant, args):
    return matches_admitted_page(grant, args["page_id"])


def receipt_matches(grant, args, data):
    selected = page_id(args["page_id"], argument=True)
    return (
        data.get("page_id") == selected
        and selected in grant.page_ids
        and data.get("workspace_id") == grant.workspace_id
    )


def details_reply(operation):
    return "Please confirm one exact Notion page ID (the UUID, not a page title or link)."


CLARIFY = "Should I read the bounded direct text of one exact Notion page ID?"
NOT_ADMITTED = "That exact page isn't available under your saved Notion read authorization."
