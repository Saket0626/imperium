"""Small versioned informal-language reference, based on the supplied playbook.

This is lexical information, not a model dialogue or user-behavior lookup.
Only an explicit standalone definition in a named informal context is admitted;
uncertain contextual meaning, unknown words and mixed work remain generative.
"""

import re

VERSION = "vance-informal-reference-v1"
# Conventional senses, not inferred intent or any statement about the speaker.
SENSES = {
    "cooked": "often means in trouble, done for, or exhausted",
    "bet": "often signals agreement, like 'okay' or 'sure'",
    "lowkey": "often means somewhat, quietly, or without drawing attention",
    "no cap": "means seriously or without exaggeration",
    "rizz": "means charm, especially when flirting",
    "mid": "means mediocre or just okay",
    "ghosted": "usually means someone stopped communicating without explanation",
    "clutch": "describes someone or something coming through at an important moment",
}
_TERMS = "|".join(re.escape(term) for term in SENSES)
_REQUEST = re.compile(
    rf"(?:what does|what's|whats|what is) ['\"]?({_TERMS})['\"]?"
    r"(?: mean)? (?:in (?:a text|texting|a message|slang)|as slang)"
    r"(?:[?,.]? (?:one sentence|short answer|keep it short|please))?"
)


def definition(normalized):
    """Return a curated lexical sense; no arbitrary-text or user-state analysis."""
    match = _REQUEST.fullmatch(normalized.replace("’", "'"))
    if match is None:
        return None
    term = match[1]
    return term, SENSES[term]
