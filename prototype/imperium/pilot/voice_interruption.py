"""Local recognition gate for reversible playback interruption, never authority.

No speaker identification, emotion inference, history, audio storage or provider.
Recognition is fallible: matching reply text can also suppress a real repetition.
"""

import re


VERSION = "vance-recognition-interruption-v1"
FILLER = {"mm", "mmm", "mhm", "hm", "hmm", "hum", "uh", "um", "huh", "hmmhmm"}
CONTROLS = {"wait", "stop", "pause", "actually", "no"}


def words(text):
    if type(text) is not str or len(text) > 2000 or "\x00" in text:
        raise ValueError("interruption-text-bounds")
    return re.findall(r"[^\W_]+", text.casefold(), re.UNICODE)


def echo_prefix(tokens, reference):
    """Bounded alignment with a partial last word, never arbitrary substitutions."""
    if not tokens or not reference:
        return False
    for start in range(len(reference)):
        part = reference[start : start + len(tokens)]
        if len(part) != len(tokens):
            continue
        errors = sum(
            a != b
            and not (
                i == len(tokens) - 1 and min(len(a), len(b)) >= 3 and (b.startswith(a) or a.startswith(b))
            )
            for i, (a, b) in enumerate(zip(tokens, part))
        )
        if errors == 0:
            return True
    return False


class InterruptionGate:
    """One ephemeral ASR segment; only decides whether to pause local playback."""

    def __init__(self):
        self.contaminated = False
        self.confirmed = False

    def offer(self, text, *, final=False, reply="", work_update=""):
        tokens, reference = words(text), words(reply)
        if self.confirmed:
            return None
        filler = bool(tokens) and (
            all(t in FILLER for t in tokens) or tokens in (["mm", "him"], ["mm", "hm"], ["uh", "huh"])
        )
        work_reference = words(work_update)
        echo = echo_prefix(tokens, reference) or echo_prefix(tokens, work_reference)
        # During a progress update, the last word of a matching partial may be
        # replaced by the decoder. Keep explicit interruption words responsive.
        unstable_work_echo = (
            not final
            and len(tokens) >= 3
            and tokens[-1] not in CONTROLS
            and echo_prefix(tokens[:-1], work_reference)
        )
        if echo or unstable_work_echo:
            self.contaminated = True
        if not tokens or filler or echo or unstable_work_echo:
            if final:
                self.contaminated = False
            return None
        if tokens[0] not in CONTROLS and len(tokens) < 2:
            return None
        self.confirmed = True
        return {"review_required": self.contaminated, "basis": "local-recognition"}
