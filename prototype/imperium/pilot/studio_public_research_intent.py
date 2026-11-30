"""Exact local composer intent for existing reviewed public-read panels.

This function never constructs an admission, calls a provider, writes a
conversation journal, or grants authority. It is only a canonical suggestion.
"""

import re

from . import crossref_public_plan as crossref, wikipedia_public_plan as wikipedia, nws_public_plan as nws
from .crossref_public_provider import DOI_GET
from . import openlibrary_public_plan as openlibrary
from .openlibrary_public_provider import ISBN_GET
from . import learn_public_plan as learn
from .learn_public_provider import SEARCH
from .wikipedia_public_provider import ARTICLE_GET
from .nws_public_provider import FORECAST_GET

VERSION = "studio-public-research-suggestion-v1"
KINDS = ("crossref-doi", "openlibrary-isbn", "learn-docs", "wikipedia-article", "nws-forecast")
MAX_TEXT_BYTES = 1024
_DOI_PREFIX = (
    r"(?:please )?(?:read|show|check|look up) (?:the )?(?:crossref metadata for doi|public doi metadata for)"
)
_ISBN_PREFIX = r"(?:please )?(?:read|show|check|look up) (?:the )?(?:open library metadata for isbn|public isbn metadata for)"
_LEARN_PREFIX = r"(?:please )?(?:search|find) Microsoft Learn public docs for"
_WIKI_PREFIX = r"(?:please )?(?:read|show|check|look up) (?:the )?(?:english wikipedia introduction for title|public wikipedia introduction for)"
_NWS_PREFIX = r"(?:read|check|show) +(?:the +)?nws +forecast +for +public +coordinates"
_PREFIXES = {
    "crossref-doi": re.compile(_DOI_PREFIX + r"(?: |\Z)", re.IGNORECASE | re.ASCII),
    "openlibrary-isbn": re.compile(_ISBN_PREFIX + r"(?: |\Z)", re.IGNORECASE | re.ASCII),
    "learn-docs": re.compile(_LEARN_PREFIX + r"(?: |\Z)", re.IGNORECASE | re.ASCII),
    "wikipedia-article": re.compile(_WIKI_PREFIX + r"(?: |\Z)", re.IGNORECASE | re.ASCII),
    "nws-forecast": re.compile(_NWS_PREFIX + r"(?: |\Z)", re.IGNORECASE | re.ASCII),
}
_DOI_LITERAL = re.compile(_DOI_PREFIX + r' "([^"\r\n]+)"\.?\Z', re.IGNORECASE | re.ASCII)
_ISBN_LITERAL = re.compile(_ISBN_PREFIX + r' "([^"\r\n]+)"\.?\Z', re.IGNORECASE | re.ASCII)
_LEARN_LITERAL = re.compile(_LEARN_PREFIX + r' "([^"\r\n]+)"\.?\Z', re.IGNORECASE | re.ASCII)
_WIKI_LITERAL = re.compile(_WIKI_PREFIX + r' "([^"\r\n]+)"\.?\Z', re.IGNORECASE | re.ASCII)


def recognize(text):
    """Closed beginning of an explicit request, including malformed exact form.

    No quoted/embedded instruction, model reply, URL, arbitrary topic/location
    or ordinary discussion is interpreted as a lookup.
    """
    if type(text) is not str:
        return None
    literal = text.strip(" ")
    return next((kind for kind in KINDS if _PREFIXES[kind].match(literal)), None)


def arguments(text, kind):
    if type(text) is not str or kind not in KINDS or recognize(text) != kind:
        return None
    try:
        if len(text.encode("utf-8")) > MAX_TEXT_BYTES or any(
            ord(c) < 32 or 127 <= ord(c) <= 159 for c in text
        ):
            return None
    except UnicodeError:
        return None
    literal = text.strip(" ")
    if kind == "crossref-doi":
        match = _DOI_LITERAL.fullmatch(literal)
        return (
            crossref.exact_arguments(f'Read Crossref metadata for DOI "{match[1]}"', DOI_GET)
            if match
            else None
        )
    if kind == "openlibrary-isbn":
        match = _ISBN_LITERAL.fullmatch(literal)
        return (
            openlibrary.exact_arguments(f'Read Open Library metadata for ISBN "{match[1]}"', ISBN_GET)
            if match
            else None
        )
    if kind == "learn-docs":
        match = _LEARN_LITERAL.fullmatch(literal)
        return (
            learn.exact_arguments(f'Search Microsoft Learn public docs for "{match[1]}"', SEARCH)
            if match
            else None
        )
    if kind == "wikipedia-article":
        match = _WIKI_LITERAL.fullmatch(literal)
        return (
            wikipedia.exact_arguments(
                f'Read English Wikipedia introduction for title "{match[1]}"', ARTICLE_GET
            )
            if match
            else None
        )
    # Keep the existing exact explicit public-coordinate grammar; do not
    # admit natural places, stored/GPS location or infer a period count.
    return nws.exact_arguments(literal, FORECAST_GET)


def prepare(text, *, available):
    """Canonical closed suggestion for an already-authenticated local owner.

    Host callers must independently establish normal owner scope/generation,
    idle state and provider-panel availability. False/unconfigured is not a
    provider error or claim of reachability. No args are returned in failure.
    """
    kind = recognize(text)
    if kind is None:
        return None
    if type(available) is not dict or available.get(kind) is not True:
        return {"version": VERSION, "kind": kind, "status": "unavailable", "args": None}
    args = arguments(text, kind)
    return {
        "version": VERSION,
        "kind": kind,
        "status": "ready" if args is not None else "invalid",
        "args": args,
    }
