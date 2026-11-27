"""Owner-literal arguments for bounded Microsoft To Do reads.

The catalog may identify an intended operation, but the model cannot invent
the list, use an unadmitted name, or silently change a requested result bound.
Only the current owner text supplies a selector; quoted names are data.
"""

import re

from .contracts import ProviderError
from .microsoft_todo_provider import (
    CAPABILITIES,
    LISTS_LIST,
    MAX_RESULTS,
    PAGE_SIZE,
    TASKS_LIST,
    list_id,
    list_name,
    resolve_list,
    MicrosoftTodoGrant,
    _bindings,
)
from .google import _validate


_SELECTOR = re.compile(
    r"\b(?:task\s+)?list\s+(?:(?P<kind>id|named|name)\b(?:\s*[:#=]\s*|\s+))?"
    r"(?:(?P<quote>[\"'`])(?P<quoted>[^\r\n]{1,512}?)(?P=quote)|(?P<plain>[A-Za-z0-9_+/-]{1,510}={0,2})(?![A-Za-z0-9_+/%=-]))",
    re.IGNORECASE,
)
_LIMITS = (
    re.compile(
        r"\b(?:first|max(?:imum)?(?:\s+of)?|limit(?:\s+to)?|up\s+to)\s+([+-]?[0-9]+)(?![0-9A-Za-z])",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:show|list|fetch|read|get)\s+(?:me\s+)?([+-]?[0-9]+)\s+(?:todo\s+)?tasks?\b", re.IGNORECASE
    ),
)
_ANOTHER = re.compile(r"\s*(?:-|/|,|\.|\band\b|\bor\b|\bto\b)\s*[+-]?[0-9]", re.IGNORECASE)


def _literal_spans(text):
    if type(text) is not str or len(text) > 16000:
        return ()
    matches = []
    for match in _SELECTOR.finditer(text):
        kind = (match["kind"] or "name").lower()
        if match["plain"] is not None and kind != "id":
            # An unquoted label is ambiguous with ordinary words (e.g. list
            # the tasks). The owner needs quotes for the exact admitted name.
            continue
        value = match["quoted"] if match["quoted"] is not None else match["plain"]
        kind = "id" if kind == "id" else "name"
        matches.append((match, kind, value))
    return tuple(matches)


def list_literals(text):
    values = []
    for _, kind, value in _literal_spans(text):
        try:
            selected = list_id(value, argument=True) if kind == "id" else list_name(value, argument=True)
        except ProviderError:
            return ()
        values.append((kind, selected))
    return tuple(dict.fromkeys(values))


def mask_list_literals(text):
    if type(text) is not str:
        return ""
    # Mask only the owner selector's data span; keep the surrounding catalog
    # cue words. Operation aliases inside a quoted list name are not intent.
    masked = list(text)
    for match, _, _ in _literal_spans(text):
        label = "quoted" if match["quoted"] is not None else "plain"
        start, end = match.span(label)
        masked[start:end] = " " * (end - start)
    return "".join(masked)


def result_limit(text):
    masked = mask_list_literals(text)
    values = []
    for pattern in _LIMITS:
        for match in pattern.finditer(masked):
            raw = match[1]
            if (
                len(raw) > 2
                or not raw.isascii()
                or not raw.isdigit()
                or raw.startswith("0")
                or _ANOTHER.match(masked[match.end() :])
            ):
                return None
            value = int(raw)
            if not 1 <= value <= MAX_RESULTS:
                return None
            values.append(value)
    unique = set(values)
    return PAGE_SIZE if not unique else next(iter(unique)) if len(unique) == 1 else None


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 16000:
        return None
    literals = list_literals(text)
    if operation == LISTS_LIST:
        return {} if not _literal_spans(text) else None
    if operation != TASKS_LIST or len(literals) != 1:
        return None
    limit = result_limit(text)
    if limit is None:
        return None
    kind, value = literals[0]
    return {"selector_type": kind, "selector": value, "max_results": limit}


def matches_admitted_list(grant, selector_type, selector):
    try:
        resolve_list(grant, selector_type, selector)
        return True
    except (ProviderError, AttributeError, TypeError, ValueError):
        return False


def mask_literals(text):
    return mask_list_literals(text)


def canonical_arguments(operation, args):
    if operation not in CAPABILITIES:
        raise ProviderError("invalid-arguments")
    _validate(args, CAPABILITIES[operation]["parameters"])
    if operation == LISTS_LIST:
        return {}
    kind = args["selector_type"]
    selected = (
        list_id(args["selector"], argument=True)
        if kind == "id"
        else list_name(args["selector"], argument=True)
    )
    return {"selector_type": kind, "selector": selected, "max_results": args.get("max_results", PAGE_SIZE)}


def matches_admitted(grant, args):
    try:
        if type(grant) is not MicrosoftTodoGrant:
            return False
        if args == {}:
            return bool(_bindings(grant.lists))
        canonical = canonical_arguments(TASKS_LIST, args)
        return matches_admitted_list(grant, canonical["selector_type"], canonical["selector"])
    except (ProviderError, TypeError, ValueError, AttributeError, KeyError):
        return False


def receipt_matches(grant, args, data):
    try:
        if (
            type(grant) is not MicrosoftTodoGrant
            or type(data) is not dict
            or data.get("microsoft_subject") != grant.subject
            or data.get("microsoft_tenant_id") != grant.tenant_id
        ):
            return False
        if args == {}:
            admitted = {item.list_id for item in _bindings(grant.lists)}
            rows = data["lists"]
            unavailable = data["unavailable_ids"]
            if type(rows) is not list or type(unavailable) is not list:
                return False
            observed = [item["list_id"] for item in rows] + unavailable
            return (
                len(observed) == len(admitted)
                and len(set(observed)) == len(observed)
                and set(observed) == admitted
                and data.get("admitted_count") == len(admitted)
            )
        canonical = canonical_arguments(TASKS_LIST, args)
        binding = resolve_list(grant, canonical["selector_type"], canonical["selector"])
        return (
            data.get("list_id") == binding.list_id
            and data["list"].get("list_id") == binding.list_id
            and data.get("selector_type") == canonical["selector_type"]
            and data.get("selector") == canonical["selector"]
            and data.get("max_results") == canonical["max_results"]
        )
    except (ProviderError, TypeError, ValueError, AttributeError, KeyError):
        return False


def details_reply(operation):
    return (
        "Please ask to list your admitted Microsoft To Do task lists."
        if operation == LISTS_LIST
        else 'Please confirm the exact list name in quotes (for example, list "Work") or the list ID, and an optional limit from 1 to 30.'
    )


CLARIFY = "Should I list your admitted Microsoft To Do lists, or read tasks from one exact list?"
NOT_ADMITTED = "That list isn't uniquely available under your saved Microsoft To Do read authorization. Please use the exact admitted list ID."
