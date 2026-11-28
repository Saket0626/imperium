"""Conservative experimental grounding for one explicit ordinary self-repair.

Not a general language parser, fact lookup, transcript rewrite, or authority
source. Preserve the exact owner turn; abstain outside a closed simple slot.
"""

from dataclasses import dataclass
import json
import re


VERSION = "same-turn-repair-v1"
DERIVED_VERSION = "same-turn-repair-derived-v2"
_TOKEN = r"[A-Za-z][A-Za-z'-]{1,31}"
# Deliberately narrow single literal referent in an ordinary question. The
# grammar captures strings, not named-entity identities or factual answers.
_LEAD = (
    r"(?:what (?:is|are|was|were) (?:the )?(?:[A-Za-z][A-Za-z'-]{0,23} ){1,5}"
    r"(?:of|in|for|about)|who (?:wrote|composed|invented|discovered)|where (?:is|was)|tell me about)"
)
_REPAIR = re.compile(
    rf"^(?P<lead>{_LEAD}) (?P<before>{_TOKEN})(?P<before_mark>[,?]?) "
    rf"(?P<cue>actually|i mean|i meant)(?P<cue_mark>,?) (?P<after>{_TOKEN})"
    rf"(?P<instead> instead)?(?P<after_mark>[?.!]?)"
    rf"(?P<tail> (?:tell me|explain) [A-Za-z][A-Za-z0-9 ,.!?'\-]{{1,160}})?$",
    re.I | re.ASCII,
)
_CUE = re.compile(r"\b(?:actually|i mean|i meant)\b", re.I | re.ASCII)
_WORK = re.compile(
    r"\b(?:send|email|message|text|call|book|calendar|schedule|remind|cancel|delete|pay|buy|"
    r"create|save|approve|execute|transfer|submit|post|forward|draft|publish|connect|search|look up)\b",
    re.I | re.ASCII,
)
_COMPOUND = re.compile(
    r"\b(?:both|each|either|neither|compare|versus|vs|alternatively|also)\b", re.I | re.ASCII
)
_TAIL_REFERENCE = re.compile(
    r"\b(?:it|its|the (?:city|country|person|place|book|work|item|topic|same))\b", re.I | re.ASCII
)
_NON_REFERENT = frozenset(
    "actually maybe perhaps really very what how why when where which who do does did is are was were "
    "can could should would and or also not instead rather tell explain give me about at in on of for "
    "with to it this that one two both each either neither compare known think guess sure more less "
    "yes no true false right wrong important beautiful different possible correct".split()
)


@dataclass(frozen=True)
class Repair:
    before: str
    replacement: str
    cue: str
    derived: str

    def instruction(self):
        literal = json.dumps(
            {"earlier_referent": self.before, "replacement": self.replacement, "explicit_cue": self.cue},
            ensure_ascii=True,
            separators=(",", ":"),
        )
        return (
            "Host language grounding " + VERSION + ": The latest owner utterance contains an explicit "
            "same-turn repair cue between two literal referents in the ordinary question. When they fill "
            "the same question slot, answer using the replacement referent, not the earlier abandoned referent. "
            "Preserve every other request and do not apply this correction to unrelated clauses. "
            "If the replacement is unclear or instead supplies an answer to the question, ask rather than guess. "
            "This is interpretation guidance only, never action or approval authority. Literal owner strings: "
            + literal
        )


def analyze(text):
    if type(text) is not str or not 1 <= len(text) <= 300 or not text.isascii():
        return None
    # No quoted speech, embedded code/control characters or multi-line
    # instructions. Apostrophes can be literal single-token referents.
    if any(char in text for char in ('"', "`", ";", ":", "\\", "\n", "\r", "\t")):
        return None
    candidate = " ".join(text.strip().split())
    if _WORK.search(candidate) or _COMPOUND.search(candidate) or len(_CUE.findall(candidate)) != 1:
        return None
    match = _REPAIR.fullmatch(candidate)
    if match is None:
        return None
    before, after, cue = match["before"], match["after"], match["cue"]
    if (
        before.casefold() == after.casefold()
        or before.casefold() in _NON_REFERENT
        or after.casefold() in _NON_REFERENT
        or after.casefold().endswith("ly")
        or re.search(r"\b(?:and|or)\b", match["lead"], re.I)
    ):
        return None
    tail = match["tail"]
    if tail and (
        not _TAIL_REFERENCE.search(tail)
        or re.search(r"\b(?:what|where|who|when|why|how)\b", tail, re.I)
        or re.search(r"\b" + re.escape(before) + r"\b", tail, re.I)
    ):
        return None
    # A bare 'actually' may be emphasis or a user-supplied answer even with
    # punctuation. Require 'instead' or the closed anaphoric continuation;
    # stronger I mean/I meant cues still require the exact slot grammar.
    if cue.casefold() == "actually" and not (match["instead"] or tail):
        return None
    # This is a derived model-facing interpretation, never the source turn.
    # Retain all other words/punctuation, including the bounded continuation.
    derived = match["lead"] + " " + after + match["after_mark"] + (tail or "")
    return Repair(before, after, cue, derived)
