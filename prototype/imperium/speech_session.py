"""One in-flight file-only speech render, with cancellation before publication.

The supplied renderer owns text checks, audio bytes, and process teardown.
This wrapper does not play audio, open a microphone, or start a worker. Cancel
requests that the current render stop; it does not report that a child exited
or that playback is quiet.
"""

from __future__ import annotations

import threading

from .speech_output import SpeechClip, SpeechError, render


_FAULTS = frozenset({"busy", "cancelled", "unavailable"})
_STATES = frozenset({"idle", "rendering", "cancelling"})


class SpeechSessionFault(Exception):
    """Bounded session reason. The message is the reason and nothing else."""

    def __init__(self, reason):
        if reason not in _FAULTS:
            raise ValueError("unknown speech session reason")
        self.reason = reason
        super().__init__(reason)


class SpeechSession:
    def __init__(self, renderer=render):
        self._renderer = renderer
        self._serial = threading.Lock()
        self._lock = threading.Lock()
        self._epoch = 0
        self._event = None
        self._state = "idle"
        self._closed = False

    def status(self):
        with self._lock:
            state = self._state
        if state not in _STATES:
            state = "idle"
        return {"state": state}

    def cancel(self):
        """Ask the current render to stop. The report is only that a request was made."""
        with self._lock:
            self._epoch += 1
            event = self._event
            if event is not None:
                event.set()
            if self._state == "rendering":
                self._state = "cancelling"
            state = self._state
        return {"cancel": "requested", "state": state}

    def close(self):
        """Permanently refuse future renders and request cancellation, without joining."""
        with self._lock:
            self._closed = True
            self._epoch += 1
            if self._event is not None:
                self._event.set()
            if self._state == "rendering":
                self._state = "cancelling"

    def generate(self, text):
        """Render one clip, or refuse when another render still owns the session."""
        if not self._serial.acquire(blocking=False):
            raise SpeechSessionFault("busy")
        try:
            with self._lock:
                if self._closed:
                    raise SpeechSessionFault("unavailable")
                epoch = self._epoch
                event = threading.Event()
                self._event = event
                self._state = "rendering"
            try:
                try:
                    clip = self._renderer(text, cancel_event=event)
                except SpeechError as error:
                    self._settle(epoch, event)
                    if error.reason == "cancel":
                        raise SpeechSessionFault("cancelled") from None
                    raise
                except SpeechSessionFault:
                    self._settle(epoch, event)
                    raise
                except Exception:
                    self._settle(epoch, event)
                    raise SpeechSessionFault("unavailable") from None
                self._settle(epoch, event)
                if type(clip) is not SpeechClip:
                    raise SpeechSessionFault("unavailable")
                return clip
            finally:
                with self._lock:
                    if self._event is event:
                        self._event = None
                    self._state = "idle"
        finally:
            self._serial.release()

    def _settle(self, epoch, event):
        # Commit the result and leave the cancellable state atomically. A later
        # cancel sees idle and cannot withdraw a result already settled here.
        # Serial ownership still excludes a successor until generate exits.
        with self._lock:
            stale = self._epoch != epoch or event.is_set()
            if self._event is event:
                self._event = None
            self._state = "idle"
        if stale:
            raise SpeechSessionFault("cancelled") from None
