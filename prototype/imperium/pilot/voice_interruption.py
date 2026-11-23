"""Local recognition gate for reversible playback interruption, never authority.

No speaker identification, emotion inference, history, audio storage or provider.
Recognition is fallible: matching reply text can also suppress a real repetition.
"""

import re


VERSION = "vance-recognition-interruption-v1"
FILLER = {"mm", "mmm", "mhm", "hm", "hmm", "hum", "uh", "um", "huh", "hmmhmm"}
NASAL_BACKCHANNELS = {("mm",), ("mmm",), ("mhm",), ("mm", "him"), ("mm", "hm")}
CONTROLS = {"wait", "stop", "pause", "actually", "no"}
_CLOCK_HOURS = {
    word: str(hour)
    for hour, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve".split(), start=1
    )
}
_CLOCK_MINUTES = {("fifteen",): "15", ("thirty",): "30", ("forty", "five"): "45"}
_CLOCK_CUES = (
    ("was", "that"),
    ("did", "you", "say"),
    ("start", "at"),
    ("starting", "at"),
    ("move", "it", "to"),
    ("change", "it", "to"),
)


def words(text):
    if type(text) is not str or len(text) > 2000 or "\x00" in text:
        raise ValueError("interruption-text-bounds")
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text.casefold().replace("’", "'"), re.UNICODE)


def _clock_openings(spoken, numeric):
    """Align a spoken quarter-hour tail with the same decoder-written digits."""
    for ending, minute in _CLOCK_MINUTES.items():
        size = len(ending)
        if len(spoken) <= size or tuple(spoken[-size:]) != ending:
            continue
        hour = _CLOCK_HOURS.get(spoken[-size - 1])
        if hour is None:
            return None
        if numeric[-2:] == [hour, minute]:
            return spoken[: -size - 1], numeric[:-2]
        if numeric[-1:] == [hour + minute]:
            return spoken[: -size - 1], numeric[:-1]
    return None


def _clock_parts(parts, *, allow_hour=False):
    period = None
    if parts[-2:] in (["a", "m"], ["p", "m"]):
        period, parts = "".join(parts[-2:]), parts[:-2]
    elif parts[-1:] in (["am"], ["pm"]):
        period, parts = parts[-1], parts[:-1]
    if not parts:
        return None
    head = parts[0]
    hour = _CLOCK_HOURS.get(head, head)
    if len(parts) == 1 and re.fullmatch(r"[0-9]{3,4}", head):
        hour, minute = head[:-2], head[-2:]
    elif len(parts) == 2 and re.fullmatch(r"[0-9]{2}", parts[1]):
        minute = parts[1]
    else:
        minute = _CLOCK_MINUTES.get(
            tuple(parts[1:]), "00" if (period or allow_hour) and len(parts) == 1 else ""
        )
    if not re.fullmatch(r"(?:[1-9]|1[0-2])", hour) or not re.fullmatch(r"[0-5][0-9]", minute):
        return None
    return (hour, minute), period


def bare_clock(tokens):
    """A time-shaped fragment is useful only within the prompt that asked for it."""
    return _clock_parts(tokens, allow_hour=True)


def _cued_clock(tokens):
    for cue in _CLOCK_CUES:
        if tuple(tokens[: len(cue)]) == cue:
            value = _clock_parts(tokens[len(cue) :])
            if value is not None:
                return cue, *value
            break
    return None


def opening_comparison(primary, alternate):
    """Find localized disagreement without deciding which decoder is right."""
    shared_suffix = 0
    for original, other in zip(reversed(primary), reversed(alternate)):
        if original != other:
            break
        shared_suffix += 1
    if not alternate:
        decision = "alternate-empty"
    elif primary == alternate:
        decision = "agree"
    elif _cued_clock_conflict(primary, alternate):
        decision = "clock-disagreement"
    elif shared_suffix >= 3 and max(len(primary), len(alternate)) - shared_suffix <= 3:
        decision = "opening-disagreement"
    else:
        decision = "other-disagreement"
        pair = _clock_openings(primary, alternate) or _clock_openings(alternate, primary)
        if pair is not None:
            left, right = pair
            if left == right:
                decision = "equivalent-clock-format"
            elif max(len(left), len(right)) <= 3:
                decision = "opening-disagreement"
    return decision, shared_suffix


def _cued_clock_conflict(primary, alternate):
    left, right = _cued_clock(primary), _cued_clock(alternate)
    return (
        left is not None
        and right is not None
        and left[0] == right[0]
        and (left[1] != right[1] or (left[2] is not None and right[2] is not None and left[2] != right[2]))
    )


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


def is_backchannel(tokens):
    return bool(tokens) and (
        all(token in FILLER for token in tokens) or tokens in (["mm", "him"], ["mm", "hm"], ["uh", "huh"])
    )


def uncertain_transcript(tokens, confidences):
    """Look for a weak detail in an accepted overlapping turn, with aligned ASR scores."""
    if len(tokens) < 2 or len(tokens) != len(confidences):
        return False
    return any(
        confidence < 0.75
        and token not in FILLER
        and (index > 0 or token not in {"ah", "er", "at", "in", "on"})
        for index, (token, confidence) in enumerate(zip(tokens, confidences, strict=True))
    )


class SegmentOpening:
    """Capture-local evidence that a decoder repeatedly changed a segment's first word."""

    def __init__(self):
        self._heads: list[str] = []
        self.unstable = False

    def observe(self, text, *, final):
        if self.unstable:
            return
        opening = next((token for token in words(text) if token not in FILLER), None)
        if opening:
            for index, prior in enumerate(self._heads):
                short, long = sorted((opening, prior), key=len)
                if short == long or (len(short) >= 2 and long.startswith(short)):
                    self._heads[index] = long
                    break
            else:
                self._heads.append(opening)
        self.unstable = len(self._heads) >= 3
        if final or self.unstable:
            self._heads.clear()


def _filtered_echo(tokens, reference, *, trailing_prefix=False):
    """Some words can be damaged by partial waveform subtraction."""
    if len(tokens) < 2 or tokens[0] in CONTROLS:
        return False
    for start in range(len(reference) - len(tokens) + 1):
        part = reference[start : start + len(tokens)]
        if part[0] != tokens[0]:
            continue
        if len(tokens) == 2:
            return True
        same_end = part[-1] == tokens[-1] or (trailing_prefix and echo_prefix(tokens[-1:], part[-1:]))
        if same_end and sum(a != b for a, b in zip(tokens[1:-1], part[1:-1], strict=True)) <= 1:
            return True
    return False


def _short_filtered_prefix(tokens, references):
    # Partially subtracted echo can still revise its first few words. Wait
    # for a longer or final transcript unless the caller uses a control.
    return (
        2 <= len(tokens) <= 4
        and not any(token in CONTROLS for token in tokens)
        and any(tokens[0] in reference for reference in references)
    )


def _distinct_mixed_tail(tokens, references):
    # Require a recognizable echo lead and at least two distinct new words.
    # The caller still gets a repeat prompt because the leading words overlapped.
    if len(tokens) < 4 or not any(echo_prefix(tokens[:2], reference) for reference in references):
        return False
    tail = tokens[-2:]
    return tail[0] != tail[1] and all(
        len(token) > 2 and token not in FILLER and not any(token in reference for reference in references)
        for token in tail
    )


def _distinct_mixed_words(tokens, references):
    # One shared word can mark a capture as possible echo. A longer,
    # stable divergence can justify a repeat, with the capture still
    # marked as contaminated.
    if len(tokens) < 6 or not any(tokens[0] in reference for reference in references):
        return False
    distinct = {
        token
        for token in tokens[1:]
        if len(token) > 2 and token not in FILLER and not any(token in reference for reference in references)
    }
    return len(distinct) >= 4


class InterruptionGate:
    """One ephemeral ASR segment; only decides whether to pause local playback."""

    def __init__(self):
        self.contaminated = False
        self.confirmed = False
        self._mixed_partial: tuple[str, ...] = ()
        self._mixed_nasal_ack = False

    def offer(
        self,
        text,
        *,
        final=False,
        reply="",
        work_update="",
        playback_filtered=False,
        playback_mixed=False,
        word_confidences=(),
    ):
        tokens = words(text)
        references = (words(reply), words(work_update))
        if self.confirmed:
            return None
        previous_partial = self._mixed_partial
        self._mixed_partial = tuple(tokens) if not final and playback_filtered and playback_mixed else ()
        self._mixed_nasal_ack |= self._mixed_partial in NASAL_BACKCHANNELS
        # Some decoders spell a hum as two single letters. Without aligned
        # scores this isolated fragment is too ambiguous to interrupt playback.
        filler = is_backchannel(tokens) or (tokens == ["m", "m"] and len(word_confidences) != len(tokens))
        echo = any(echo_prefix(tokens, reference) for reference in references)
        if playback_filtered and not echo:
            echo = len(tokens) >= 3 and any(_filtered_echo(tokens, reference) for reference in references)
            if (
                not echo
                and not final
                and (
                    _short_filtered_prefix(tokens, references)
                    or any(
                        _filtered_echo(tokens, reference, trailing_prefix=True) for reference in references
                    )
                )
            ):
                return None
        # One trailing mismatch after matching the reply can be a partial
        # decoder revision. A final mismatch or further new words still count.
        unstable_echo = (
            not final
            and len(tokens) >= 3
            and tokens[-1] not in CONTROLS
            and any(echo_prefix(tokens[:-1], reference) for reference in references)
        )
        if echo or unstable_echo:
            self.contaminated = True
        if not tokens or filler or echo or unstable_echo:
            if final:
                self.contaminated = False
            return None
        if playback_filtered and self.contaminated and tokens[0] not in CONTROLS:
            if not (
                final
                and playback_mixed
                and (
                    _distinct_mixed_tail(tokens, references)
                    or (tuple(tokens) == previous_partial and _distinct_mixed_words(tokens, references))
                )
            ):
                return None
        if playback_mixed and not any(token in CONTROLS for token in tokens):
            if (
                final
                and self._mixed_nasal_ack
                and tuple(tokens[:-1]) in NASAL_BACKCHANNELS
                and tuple(tokens) != previous_partial
            ):
                # The final score can be high even when a hum has acquired a new word.
                return None
            short = len(tokens) < 3
            if short and not final:
                # A finalized segment can precede more speech in this capture.
                finalized_pause = (
                    tokens == ["hold", "on"] and len(word_confidences) == 2 and min(word_confidences) >= 0.90
                )
                if not finalized_pause:
                    return None
            # A confident hum cannot validate the other guessed words.
            if (
                (short or any(token in FILLER for token in tokens))
                and len(word_confidences) == len(tokens)
                and not any(
                    token not in FILLER and confidence >= 0.75
                    for token, confidence in zip(tokens, word_confidences, strict=True)
                )
            ):
                return None
        if tokens[0] not in CONTROLS and len(tokens) < 2:
            return None
        if not final and tokens[0] in FILLER:
            # A backchannel can temporarily acquire a guessed word. A
            # leading filler is not independent evidence for that partial.
            spoken = [token for token in tokens if token not in FILLER]
            if len(spoken) == 1 and spoken[0] not in CONTROLS:
                return None
        self.confirmed = True
        return {"review_required": self.contaminated, "basis": "local-recognition"}
