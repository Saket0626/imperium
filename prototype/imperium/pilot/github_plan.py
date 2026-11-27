"""Owner-literal proof for narrow GitHub reads, never provider/model content."""

import re

from .contracts import ProviderError
from .github_provider import ISSUE_GET, PULL_GET, REPOSITORY_GET, MAX_NUMBER, repository_name


_REPO = re.compile(
    r"(?<![A-Za-z0-9._/@-])([A-Za-z0-9][A-Za-z0-9_-]{0,63}/[A-Za-z0-9._-]{1,100})"
    r"(?![A-Za-z0-9._/@-])",
    re.ASCII,
)
_ITEM = re.compile(
    r"(?:\b(?:issue|pull\s+request|pr)\s*[:#]?\s*|(?<!\w)#)([+-]?[0-9]{1,12})"
    r"(?![A-Za-z0-9_]|[./-][0-9])",
    re.IGNORECASE | re.ASCII,
)
_ANOTHER = re.compile(r"\s*(?:,|\band\b|\bor\b|/|-)\s*#?\s*[0-9]", re.IGNORECASE | re.ASCII)


def repository_literals(text):
    if type(text) is not str:
        return ()
    found = []
    for match in _REPO.finditer(text):
        name = match[1]
        before = text[match.start() - 1] if match.start() else ""
        after = text[match.end()] if match.end() < len(text) else ""
        quoted = bool(before and before == after and before in "\"'`")
        if not quoted and name.endswith("."):
            # Unquoted terminal punctuation is not part of a sentence's repo
            # reference. A literal dot-suffixed repository must be quoted.
            if name.endswith("..") or (after and not after.isspace()):
                return ()
            name = name[:-1]
        try:
            found.append(repository_name(name, argument=True))
        except ProviderError:
            return ()
    return tuple(dict.fromkeys(found))


def mask_repository_literals(text):
    # Slash-delimited names are data, not operation aliases. Mask only for
    # catalog selection; exact proof always reads original owner text.
    return _REPO.sub(" ", text)


def item_number_literals(text):
    values = []
    masked = mask_repository_literals(text)
    for match in _ITEM.finditer(masked):
        number = int(match[1])
        if match[1] != str(number) or not 1 <= number <= MAX_NUMBER or _ANOTHER.match(masked[match.end() :]):
            return ()
        values.append(number)
    return tuple(dict.fromkeys(values))


def exact_arguments(text, operation):
    repositories = repository_literals(text)
    if len(repositories) != 1:
        return None
    result: dict[str, str | int] = {"repository": repositories[0]}
    if operation in (ISSUE_GET, PULL_GET):
        numbers = item_number_literals(text)
        if len(numbers) != 1:
            return None
        result["number"] = numbers[0]
    elif operation != REPOSITORY_GET:
        return None
    return result


def matches_admitted_repository(grant, repository):
    return grant is not None and any(
        binding.full_name == repository for binding in getattr(grant, "repositories", ())
    )


def mask_literals(text):
    return mask_repository_literals(text)


def canonical_arguments(operation, args):
    return args | {"repository": repository_name(args["repository"], argument=True)}


def matches_admitted(grant, args):
    return matches_admitted_repository(grant, args["repository"])


def receipt_matches(grant, args, data):
    selected = repository_name(args["repository"], argument=True)
    return data.get("repository") == selected and any(
        item.full_name == selected and item.repository_id == data.get("repository_id")
        for item in grant.repositories
    )


def details_reply(operation):
    return (
        "Please confirm one exact GitHub repository as OWNER/REPO and the issue or pull request number."
        if operation != REPOSITORY_GET
        else "Please confirm one exact GitHub repository as OWNER/REPO."
    )


CLARIFY = "Should I check GitHub repository metadata, one exact issue, or one exact pull request?"
NOT_ADMITTED = "That exact repository isn't available under your saved GitHub read authorization."
