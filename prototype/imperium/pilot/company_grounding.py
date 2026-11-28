"""Conservative owner-source check for explicit Company memory claims.

No retrieval, emotion inference, action authority, model rewrite, or broad
semantic truth claim. The caller supplies the already scoped host snapshot.
"""

from __future__ import annotations

import re
import unicodedata


_CLAIM = re.compile(
    r"\b(?P<speaker>i|we)\s+(?:(?:do|still|clearly|vividly|also)\s+){0,2}"
    r"(?:remember|recall|recollect)\b(?!\s+to\b)",
    re.I,
)
_ATTRIBUTED = re.compile(
    r"\s+(?:that\s+)?you\s+(?:"
    r"(?:said|saying|mentioned|mentioning)(?:\s+to\s+me)?|"
    r"(?:told|telling)\s+me|(?:wrote|writing)(?:\s+to\s+me)?"
    r")(?:\s+earlier|\s+before)?\s*[: ,]?\s*(?:that\s+)?(?P<detail>.+)\Z",
    re.I,
)
_SENTENCE = re.compile(r"""(?<=[.!?。？！؟])\s+|(?<=[.!?。？！؟]["'])\s+|[\n\r]+""")
_CONTROLS = re.compile(
    r"^(?:remember\s+[^:]{1,80}:|forget\s|company\s|home\s|priority mute\b|human channel\b|resume company\b)",
    re.I,
)
_LITERAL = re.compile(
    r"^(?:(?:please\s+)?(?:write|compose|draft|create|tell|make up)\s+(?:me\s+)?"
    r"(?:a\s+|an\s+)?(?:short\s+)?(?:fictional\s+(?:story|scene|dialogue|monologue|character)|"
    r"(?:story|poem|scene|dialogue)\b)|(?:what tense|what does|explain|translate|rewrite|proofread|summarize)\b)",
    re.I,
)
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"|(?<!\w)\'(?:[^\'\n]|(?<=\w)\'(?=\w))*\'(?!\w)')


def _normal(value):
    if type(value) is not str:
        return None
    value = unicodedata.normalize("NFKC", value).translate(str.maketrans("’‘“”", "''\"\""))
    value = "".join(char for char in value if unicodedata.category(char) != "Cf")
    return " ".join(value.split()).strip()


def _canonical(value):
    value = _normal(value)
    if value is None:
        return None
    # Formatting-only normalization, not fuzzy word or fact matching.
    value = value.strip(" \"'").rstrip(".!?。？！؟").strip(" \"'")
    return value.casefold()


def _owner_variants(value):
    value = _canonical(value)
    if not value:
        return set()
    variants = {value}
    # Only the leading explicit first-person pronoun is transformed. Do
    # not rewrite arbitrary text, names, dates, negatives or clauses.
    for pattern, replacement in (
        (r"^i'm\b", "you're"),
        (r"^i am\b", "you are"),
        (r"^i've\b", "you've"),
        (r"^i have\b", "you have"),
        (r"^i was\b", "you were"),
        (r"^i wasn't\b", "you weren't"),
        (r"^i\s+", "you "),
        (r"^my\s+", "your "),
    ):
        if re.match(pattern, value):
            other = re.sub(pattern, replacement, value, count=1)
            # Possessives refer to that same explicitly speaking owner.
            # Do not transform nested quotations or reported speech.
            if '"' not in value and not re.search(r"\b(?:said|wrote|quoted|told|saying)\b", value):
                other = re.sub(r"\bmy\b", "your", other)
            variants.add(other)
            break
    return variants


def _prior_sources(history, facts, user_text):
    result = set()
    current = _normal(user_text)
    # A malformed/mismatched history cannot accidentally grant a prior
    # source. The last row must be the exact current owner utterance.
    if isinstance(history, list) and history:
        latest = history[-1]
        if (
            type(latest) is dict
            and latest.get("role") == "user"
            and _normal(latest.get("content")) == current
        ):
            for row in history[-24:-1]:
                if type(row) is not dict or row.get("role") != "user":
                    continue
                content = _normal(row.get("content"))
                if not content or len(content) > 6000 or _CONTROLS.match(content):
                    continue
                # One complete prior owner sentence or whole turn. Never a
                # fragment, substring, assistant utterance, or arbitrary mix.
                for statement in {content, *_SENTENCE.split(content)}:
                    result.update(_owner_variants(statement))
    if isinstance(facts, list):
        for row in facts[:50]:
            # Only the host memory_rows() source-verified projection may
            # supply this marker. The bundled offline knowledge is not an
            # owner's personal memory.
            if (
                type(row) is not dict
                or type(row.get("owner_command")) is not int
                or row["owner_command"] != 1
                or type(row.get("source")) is not str
            ):
                continue
            content = _normal(row.get("content"))
            if content and len(content) <= 2000:
                result.update(_owner_variants(content))
    return result


def unsupported_memory(reply, user_text, *, history=None, facts=None):
    """True only for a recognizable positive personal recall assertion
    lacking complete literal attribution to a scoped owner source.

    Current disclosures do not become prior memory; ordinary present-tense
    acknowledgement and explicit language/quoted fiction remain generative.
    """
    text = _normal(reply)
    if not text:
        return False
    if _LITERAL.match(_normal(user_text) or ""):
        text = _QUOTED.sub('""', text)
    if not _CLAIM.search(text):
        return False
    sources = _prior_sources(history, facts, user_text)
    for sentence in _SENTENCE.split(text):
        claims = list(_CLAIM.finditer(sentence))
        for claim in claims:
            if claim["speaker"].casefold() != "i":
                return True
            attribution = _ATTRIBUTED.fullmatch(sentence[claim.end() :])
            if attribution is None or _canonical(attribution["detail"]) not in sources:
                return True
            detail = attribution["detail"].strip()
            # A literal first-person quotation must actually be marked as
            # such, so the assistant never adopts the owner's identity.
            if re.match(r"^(?:i\b|i'|my\b|we\b|we'|our\b)", _canonical(detail) or "", re.I):
                if not _QUOTED.fullmatch(detail.rstrip(".!?。？！؟").strip()):
                    return True
    return False
