"""Exact owner literal create command, never inferred model authority."""

import json

from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .microsoft_todo_create_provider import CREATE, canonical_arguments, _grant_value

PREFIX = "Create Microsoft To Do task "


def exact_arguments(text, operation=CREATE):
    if type(text) is not str or operation != CREATE or len(text) > 1500 or not text.startswith(PREFIX):
        return None
    try:
        return canonical_arguments(
            operation,
            json.loads(
                text[len(PREFIX) :],
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            ),
        )
    except (ProviderError, ValueError, TypeError, UnicodeError, RecursionError):
        return None


def mask_literals(text):
    if exact_arguments(text) is not None:
        return "Create Microsoft To Do task [reviewed literal omitted]"
    return text if type(text) is str else ""


def matches_admitted(grant, args, now):
    try:
        return _grant_value(grant, canonical_arguments(CREATE, args)["list_id"], now) is grant
    except (ProviderError, ValueError, TypeError):
        return False


def command(args):
    value = canonical_arguments(CREATE, args)
    return PREFIX + json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
