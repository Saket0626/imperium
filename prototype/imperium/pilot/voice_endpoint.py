"""Bounded end-of-turn suggestions from received ASR, never action authority.

English phrase heuristics are fallible. Explicit patience/manual Finish win.
No model call, transcript rewriting, speaker inference or durable memory.
"""

import re

from .voice_capture import CAPTURE_ID


VERSION = "vance-asr-endpoint-v1"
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


class EndpointPolicy:
    def __init__(self):
        self.cursor = self.changed_at = self.revision = 0
        self.text = ""
        self.receipts = {}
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
            if revision != self.revision:
                self.counts["stale"] += 1
                return {"finish": False, "retry_ms": 200, "reason": "stale-check"}
            return dict(result)
        if len(self.receipts) >= 32:
            return {"finish": False, "retry_ms": 0, "reason": "manual-finish-required"}
        self.counts["checks"] += 1
        if cursor > self.cursor:
            # Accepted media is still queued for recognition. Allow another
            # check after it catches up, without granting end-of-turn authority.
            result = {"finish": False, "retry_ms": 120, "reason": "recognizer-pending"}
            self.counts["deferred"] += 1
            self.receipts[check_id] = (args, self.revision, result)
            return dict(result)
        tokens = re.findall(r"[^\W_]+", self.text.casefold())
        normalized = " ".join(tokens)
        incomplete = bool(tokens) and (tokens[-1] in TRAILING or normalized.endswith(PAUSING))
        required = min(3000, patience_ms + (0 if explicit else extra_ms + (800 if incomplete else 0)))
        missing: float = required - silence_ms
        reason = "unfinished-phrase" if incomplete and not explicit else "silence"
        if not explicit and self.text:
            settling = 250 - (cursor - self.changed_at) / 16
            if settling > missing:
                missing, reason = settling, "recognizer-settling"
        result = {
            "finish": missing <= 0,
            "retry_ms": max(80, min(250, round(missing))) if missing > 0 else 0,
            "reason": reason,
            "required_silence_ms": required,
        }
        self.counts["suggested_finish" if result["finish"] else "deferred"] += 1
        self.receipts[check_id] = (args, self.revision, dict(result))
        return result

    def snapshot(self):
        return {"protocol": VERSION, **self.counts}
