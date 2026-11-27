"""Transient, one-use exact foreground work speech grants.

The host owns the work proof/message and supplies the independent current
receipt/lease check. This object has no executor, history, approval, provider
call or caller-supplied text path. The primary conversation remains separate.
"""

import math
import re
import secrets
import threading

from .local_speech import MAX_TEXT


PROTOCOL = "vance-work-speech-media-v1"
START_TTL = 1.5
PLAYBACK_TTL = 25.0
_ACTION = re.compile(r"[a-f0-9]{32}\Z")
_REQUEST = re.compile(r"[a-f0-9]{24}\Z")


class WorkSpeechGrant:
    def __init__(self, *, generation, request, action_id, result, message, current, clock):
        if (
            type(generation) is not int
            or not 0 <= generation < 1_000_000_000
            or (request is not None and (type(request) is not str or not _REQUEST.fullmatch(request)))
            or type(action_id) is not str
            or not _ACTION.fullmatch(action_id)
            or type(result) is not bool
            or type(message) is not str
            or not message.strip()
            or len(message) > MAX_TEXT
            or "\x00" in message
            or not callable(current)
            or not callable(clock)
        ):
            raise ValueError("invalid-work-speech-grant")
        try:
            message.encode("utf-8")
        except UnicodeError:
            raise ValueError("invalid-work-speech-message") from None
        issued_at = clock()
        if type(issued_at) not in (float, int) or not math.isfinite(issued_at) or issued_at < 0:
            raise ValueError("invalid-work-speech-clock")
        self.token = secrets.token_hex(16)
        self.generation, self.request, self.action_id, self.result = generation, request, action_id, result
        self._message, self._check, self._clock = message, current, clock
        self._issued_at = issued_at
        self._reserved = False
        self._retired = False
        self._lock = threading.Lock()

    def _fresh(self, bound):
        try:
            age = self._clock() - self._issued_at
            return 0 <= age <= bound
        except Exception:
            return False

    def claim(self, token, generation, start, end):
        """One exact complete message; offsets are authorization, never text."""
        with self._lock:
            if (
                self._retired
                or self._reserved
                or not self._fresh(START_TTL)
                or type(token) is not str
                or not token.isascii()
                or not secrets.compare_digest(token, self.token)
                or type(generation) is not int
                or generation != self.generation
                or type(start) is not int
                or type(end) is not int
                or start != 0
                or end != len(self._message)
            ):
                return None
            self._reserved = True
            message = self._message
        # Never hold the grant lock across host/database revalidation.
        if not self._current(START_TTL):
            self.retire()
            return None
        return message

    def _current(self, ttl):
        with self._lock:
            if self._retired or not self._reserved or not self._fresh(ttl):
                return False
            check = self._check
        try:
            if check() is not True:
                return False
        except Exception:
            return False
        with self._lock:
            return not self._retired and self._fresh(ttl)

    def current(self):
        """Fresh host proof at rendering, transport and browser-drain fences."""
        with self._lock:
            if not self._reserved:
                return False
        allowed = self._current(PLAYBACK_TTL)
        if not allowed:
            self.retire()
        return allowed

    def retire(self):
        with self._lock:
            self._retired = True
            self._message = ""
            self._check = lambda: False
