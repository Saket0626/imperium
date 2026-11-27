"""Literal local speech aliases, preserving original Unicode codepoint offsets.

Only the presentation layer consumes the transformed text. Neither the saved
reply nor its playback coordinates change, and no client-supplied spoken text
is accepted by the media endpoint.
"""

from dataclasses import dataclass
import unicodedata

from .profiles import _pronunciation_text

MAX_ALIASES = 24
MAX_EXPANSION = 800
MAX_RANGE = 180
PROTOCOL = "vance-local-pronunciations-v1"


class PronunciationConflict(ValueError):
    """Conflicting literal names cannot select a pronunciation arbitrarily."""


@dataclass(frozen=True)
class Alias:
    start: int
    end: int
    guide: str


def _fold(text: str) -> str:
    # Canonical decomposition keeps even precomposed Hangul and decomposed
    # Latin/Indic spellings comparable. Casefold is not transliteration.
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", text).casefold())


def _shadow(text: str) -> tuple[str, dict[int, int]]:
    """Map only complete original clusters to folded offsets.

    A partial match inside a combining sequence or casefold expansion (e.g.
    's' inside ß) must not produce an original-range alias.
    """
    parts: list[str] = []
    boundary = {0: 0}
    start = offset = 0

    def append(end: int):
        nonlocal start, offset
        value = _fold(text[start:end])
        parts.append(value)
        offset += len(value)
        boundary[offset] = end
        start = end

    for index in range(1, len(text)):
        if not unicodedata.category(text[index]).startswith("M"):
            append(index)
    if text:
        append(len(text))
    return "".join(parts), boundary


def _word(character: str) -> bool:
    category = unicodedata.category(character)
    return category[0] in "LMN" or category == "Pc"


def _whole_name(text: str, start: int, end: int) -> bool:
    # Match literal names, not substrings in identifiers, contacts or URLs.
    glued = "@+/'’‐‑-\\"
    if start and (_word(text[start - 1]) or text[start - 1] in glued + "."):
        return False
    if end < len(text) and (_word(text[end]) or text[end] in glued):
        return False
    if end + 1 < len(text) and text[end] == "." and (_word(text[end + 1]) or text[end + 1] in "/\\"):
        return False
    return True


def aliases_for(text: str, pronunciations: dict[str, str]) -> tuple[Alias, ...]:
    """Resolve complete literal names once against the exact selected reply.

    Longest containing name wins; incompatible exact matches or crossing
    overlaps are rejected rather than guessing which pronunciation was meant.
    Aliases never recurse into their own guides.
    """
    if not pronunciations or not text:
        return ()
    shadow, boundaries = _shadow(text)
    candidates: dict[tuple[int, int], set[str]] = {}
    for name, guide in pronunciations.items():
        if (
            not isinstance(name, str)
            or not isinstance(guide, str)
            or not _pronunciation_text(name, 80)
            or not _pronunciation_text(guide, 160)
        ):
            continue
        needle = _fold(name)
        offset = 0
        while (at := shadow.find(needle, offset)) >= 0:
            offset = at + 1
            start, end = boundaries.get(at), boundaries.get(at + len(needle))
            if (
                start is not None
                and end is not None
                and end - start <= MAX_RANGE
                and _whole_name(text, start, end)
            ):
                candidates.setdefault((start, end), set()).add(guide)

    selected: list[Alias] = []
    for (start, end), guides in sorted(candidates.items(), key=lambda item: (item[0][0], -item[0][1])):
        if len(guides) != 1:
            raise PronunciationConflict("conflicting-pronunciation")
        if selected and start < selected[-1].end:
            if end <= selected[-1].end:
                continue
            raise PronunciationConflict("overlapping-pronunciations")
        selected.append(Alias(start, end, next(iter(guides))))

    bounded: list[Alias] = []
    remaining = MAX_EXPANSION
    for alias in selected:
        growth = max(0, len(alias.guide) - (alias.end - alias.start))
        if growth > remaining:
            continue
        if len(bounded) >= MAX_ALIASES:
            break
        bounded.append(alias)
        remaining -= growth
    return tuple(bounded)


def spoken_reference(text: str, aliases: tuple[Alias, ...]) -> str:
    """Reference only, for local echo comparison against the spoken names."""
    for alias in reversed(aliases):
        text = text[: alias.start] + alias.guide + text[alias.end :]
    return text


def render_range(text: str, aliases: tuple[Alias, ...], start: int, end: int) -> str:
    """Render only a bounded original range that contains whole active aliases."""
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(text)
        or end - start > MAX_RANGE
    ):
        raise ValueError("invalid-pronunciation-range")
    offset, previous = start, 0
    parts: list[str] = []
    for alias in aliases:
        if not previous <= alias.start < alias.end <= len(text) or not _pronunciation_text(alias.guide, 160):
            raise ValueError("invalid-pronunciation-plan")
        previous = alias.end
        if alias.end <= start or alias.start >= end:
            continue
        if alias.start < start or alias.end > end:
            raise ValueError("split-pronunciation-range")
        parts.extend((text[offset : alias.start], alias.guide))
        offset = alias.end
    parts.append(text[offset:end])
    rendered = "".join(parts)
    if not rendered.strip() or len(rendered) > MAX_RANGE:
        raise ValueError("invalid-rendered-pronunciation-range")
    return rendered
