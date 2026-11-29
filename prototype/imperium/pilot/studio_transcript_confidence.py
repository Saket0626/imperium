"""Capture-local aligned ASR confidence review for explicit speech repair.

No transcript editing, emotion/identity inference, execution authority,
provider, model call, durable score or audio. A positive result only opts
an otherwise automatic local capture into the existing manual review.
"""

from __future__ import annotations

import math
import re

from .voice_interruption import uncertain_transcript, words


_MEANT_DATE = re.compile(
    r"(?:(?:mm|mmm|mhm|mm hm|mm him) )?(?:(?:no|wait|hold on) )?(?:actually )?i meant (?P<target>.+)\Z"
)
_DATE_WORDS = frozenset(
    "monday tuesday wednesday thursday friday saturday sunday today tomorrow january february march april may june july august september october november december date time afternoon morning evening".split()
)


def explicit_repair(text):
    # The existing explicit correction grammar remains authoritative for
    # the lexical cue. The narrower I-meant date form also recognizes ASR's
    # spelled date words, only to offer review (never to choose work/date).
    from .revisions import spoken_correction

    if spoken_correction(text):
        return True
    if any(char in text for char in '"`\r\n\t\x00;'):
        return False
    match = _MEANT_DATE.fullmatch(" ".join(words(text)))
    return bool(match and any(token in _DATE_WORDS or token.isdecimal() for token in match["target"].split()))


class AlignedFinalScores:
    """Exact final segments only, same bounded text assembly as Studio.

    One missing, invalid or misaligned nonempty segment disables the
    optional confidence signal for the whole capture. Never transfer a
    partial's scores to a later final result or infer missing metadata.
    """

    def __init__(self):
        self.parts: list[str] = []
        self.scores: list[float] = []
        self.valid = True

    def clear(self):
        self.parts.clear()
        self.scores.clear()
        self.valid = True

    def _invalidate(self):
        self.parts.clear()
        self.scores.clear()
        self.valid = False

    def append(self, text, scores):
        if not self.valid:
            return
        if (
            type(text) is not str
            or len(text) > 2000
            or "\x00" in text
            or not isinstance(scores, (tuple, list))
        ):
            self._invalidate()
            return
        if not text:
            if scores:
                self._invalidate()
            return
        literal_units = text.split()
        if (
            not literal_units
            or len(self.parts) >= 65
            or sum(map(len, self.parts)) + len(text) > 2000
            or len(literal_units) != len(scores)
            or any(len(words(unit)) != 1 for unit in literal_units)
            or any(
                type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1
                for score in scores
            )
        ):
            self._invalidate()
            return
        self.parts.append(text)
        self.scores.extend(float(score) for score in scores)

    def review_required(self, text, *, automatic, confirmed_interruption):
        if (
            automatic is not True
            or type(confirmed_interruption) is not bool
            or not self.valid
            or type(text) is not str
            or not 1 <= len(text) <= 2000
            or "\x00" in text
            or " ".join(self.parts).strip() != text
        ):
            return False
        tokens = words(text)
        if len(tokens) != len(self.scores) or (not confirmed_interruption and not explicit_repair(text)):
            return False
        return uncertain_transcript(tokens, self.scores)
