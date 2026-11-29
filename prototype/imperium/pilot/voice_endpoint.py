"""Bounded end-of-turn suggestions from received ASR, never action authority.

English phrase heuristics are fallible. Explicit patience/manual Finish win.
No model call, transcript rewriting, speaker inference or durable memory.
"""

import re
import time

from .voice_capture import CAPTURE_ID


VERSION = "vance-asr-endpoint-v1"
_DECODE_WAIT_SECONDS = 0.35
_STALE = {"finish": False, "retry_ms": 200, "reason": "stale-check"}
TRAILING = {
    "uh",
    "um",
    "er",
    "and",
    "or",
    "but",
    "because",
    "to",
    "with",
    "about",
    "for",
    "at",
    "on",
    "the",
    "a",
    "actually",
}
PAUSING = ("let me think", "i was thinking", "i was uh thinking", "i mean")
_CLAUSE_TRAILING = {"if", "whether", "unless", "although", "until"}
_OPEN_POLITE_REQUEST = re.compile(r"(?:(?:uh|um|er) )?(?:could|would|can|will) you please\Z")
_OPEN_REPAIR_PREFIX = re.compile(
    r"(?:(?:mm|mmm|mhm|mm hm|mm him|uh|um|er) )?"
    r"(?:(?:no|wait|hold on) )?(?:actually )?(?:i meant|make that)\Z"
)


class EndpointPolicy:
    def __init__(self, *, clock=time.monotonic):
        self.clock = clock
        self.cursor = self.changed_at = self.revision = 0
        self.text = ""
        self.receipts = {}
        self.pending: tuple[str, float] | None = None
        self.counts = {"checks": 0, "deferred": 0, "suggested_finish": 0, "stale": 0}

    def observe(self, text, source_end_sample):
        if (
            type(text) is not str
            or len(text) > 2000
            or "\x00" in text
            or type(source_end_sample) is not int
            or not self.cursor <= source_end_sample <= 16000 * 180
        ):
            raise ValueError("endpoint-observation")
        self.cursor = source_end_sample
        if text != self.text:
            self.text, self.changed_at = text, source_end_sample
            self.revision += 1

    def check(self, check_id, cursor, silence_ms, patience_ms, explicit, extra_ms, *, received_cursor=None):
        available = self.cursor if received_cursor is None else received_cursor
        if (
            type(check_id) is not str
            or not CAPTURE_ID.fullmatch(check_id)
            or type(cursor) is not int
            or not 0 <= cursor <= available
            or type(silence_ms) is not int
            or not 0 <= silence_ms <= cursor / 16 + 200
            or type(patience_ms) is not int
            or not 500 <= patience_ms <= 2500
            or type(explicit) is not bool
            or type(extra_ms) is not int
            or extra_ms not in (0, 200)
        ):
            raise ValueError("endpoint-check")
        args = (cursor, silence_ms, patience_ms, explicit, extra_ms)
        if check_id in self.receipts:
            prior_args, revision, result = self.receipts[check_id]
            if prior_args != args:
                raise ValueError("endpoint-conflicting-check")
            if result is None:
                return None
            if revision != self.revision:
                self.counts["stale"] += 1
                return dict(_STALE)
            return dict(result)
        self.cancel_pending()
        if len(self.receipts) >= 32:
            return {"finish": False, "retry_ms": 0, "reason": "manual-finish-required"}
        self.counts["checks"] += 1
        if cursor > self.cursor:
            self.pending = (check_id, self.clock() + _DECODE_WAIT_SECONDS)
            self.receipts[check_id] = (args, self.revision, None)
            return None
        return self._complete(check_id, args, self._decide(*args))

    def cancel_pending(self):
        if self.pending is not None:
            check_id, _ = self.pending
            args, _, _ = self.receipts[check_id]
            self.pending = None
            self.receipts[check_id] = (args, self.revision, dict(_STALE))
            self.counts["stale"] += 1

    def poll(self):
        if self.pending is None:
            return None
        check_id, deadline = self.pending
        args, revision, _ = self.receipts[check_id]
        if self.clock() >= deadline:
            result = {"finish": False, "retry_ms": 120, "reason": "recognizer-pending"}
        elif args[0] > self.cursor:
            return None
        elif revision != self.revision:
            # Speech or a new transcript revision can make the original silence
            # observation stale, including with explicitly configured patience.
            self.counts["stale"] += 1
            result = dict(_STALE)
        else:
            result = self._decide(*args)
        self.pending = None
        return check_id, self._complete(check_id, args, result)

    def _decide(self, cursor, silence_ms, patience_ms, explicit, extra_ms):
        # A check for audio before the latest text revision cannot settle a
        # later phrase. This applies even with explicitly chosen patience.
        if cursor < self.changed_at:
            self.counts["stale"] += 1
            return dict(_STALE)
        tokens = re.findall(r"[^\W_]+", self.text.casefold())
        normalized = " ".join(tokens)
        # Subordinate-clause openings and a bare polite modal request often
        # precede a long internal pause ("let me know if ... Thursday works").
        # They receive the same bounded advisory hold as conjunctions, never
        # a longer/action-specific lock. A finished "send it please" is not
        # a bare request. Quoting a word is a common complete lexical phrase.
        open_clause = bool(tokens) and tokens[-1] in _CLAUSE_TRAILING and tokens[-3:-1] != ["word", "is"]
        # A bare explicit repair opener also needs its referent. Match the
        # whole unfinished utterance, not "that is what I meant". This
        # suggests the existing bounded wait, never a correction target.
        incomplete = bool(tokens) and (
            tokens[-1] in TRAILING
            or open_clause
            or normalized.endswith(PAUSING)
            or _OPEN_POLITE_REQUEST.fullmatch(normalized) is not None
            or _OPEN_REPAIR_PREFIX.fullmatch(normalized) is not None
        )
        required = min(3000, patience_ms + (0 if explicit else extra_ms + (800 if incomplete else 0)))
        missing: float = required - silence_ms
        reason = "unfinished-phrase" if incomplete and not explicit else "silence"
        if not explicit and self.text:
            settling = 250 - (cursor - self.changed_at) / 16
            if settling > missing:
                missing, reason = settling, "recognizer-settling"
        return {
            "finish": missing <= 0,
            "retry_ms": max(80, min(250, round(missing))) if missing > 0 else 0,
            "reason": reason,
            "required_silence_ms": required,
        }

    def _complete(self, check_id, args, result):
        self.counts["suggested_finish" if result["finish"] else "deferred"] += 1
        self.receipts[check_id] = (args, self.revision, dict(result))
        return result

    def snapshot(self):
        return {"protocol": VERSION, **self.counts}
