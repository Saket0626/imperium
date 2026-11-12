"""One prepared file transcription, with cancellation before publication.

The supplied transcriber owns audio checks and process teardown. This wrapper
does not open a microphone, start a worker, store audio, or keep a transcript.
Cancel asks the current transcription to stop. It does not report that a child
exited.
"""

from __future__ import annotations

import hashlib
import threading
import uuid

from .file_asr import TRANSCRIPT_CAP, WEIGHT_SHA256, ASRError, Transcript, transcribe


_FAULTS = frozenset({"stale", "cancelled", "unavailable", "busy"})
_STATES = frozenset({"idle", "rendering", "cancelling"})
_HEX = frozenset("0123456789abcdef")


class ASRSessionFault(Exception):
    """Bounded session reason. The message is the reason and nothing else."""

    def __init__(self, reason):
        if reason not in _FAULTS:
            raise ValueError("unknown asr session reason")
        self.reason = reason
        super().__init__(reason)


class ASRSession:
    def __init__(self, transcriber=transcribe):
        self._transcriber = transcriber
        self._serial = threading.Lock()
        self._lock = threading.Lock()
        self._epoch = 0
        self._prepared = None
        self._event = None
        self._state = "idle"
        self._closed = False

    def status(self):
        with self._lock:
            state = self._state
        if state not in _STATES:
            state = "idle"
        return {"state": state}

    def prepare(self):
        """Bind one future upload. A newer prepare retires the previous id."""
        with self._lock:
            if self._closed:
                raise ASRSessionFault("unavailable")
            self._epoch += 1
            if self._event is not None:
                self._event.set()
            if self._state == "rendering":
                self._state = "cancelling"
            identity = str(uuid.uuid4())
            self._prepared = (identity, self._epoch)
            return {"status": "asr-prepared", "id": identity, "epoch": self._epoch}

    def cancel(self):
        """Drop the reservation and ask the current transcription to stop."""
        with self._lock:
            self._epoch += 1
            self._prepared = None
            if self._event is not None:
                self._event.set()
            if self._state == "rendering":
                self._state = "cancelling"
            state = self._state
        if state not in _STATES:
            state = "idle"
        return {"cancel": "requested", "state": state}

    def close(self):
        """Refuse later work and request cancellation, without joining."""
        with self._lock:
            self._closed = True
            self._epoch += 1
            self._prepared = None
            if self._event is not None:
                self._event.set()
            if self._state == "rendering":
                self._state = "cancelling"

    def recognize(self, identity, epoch, data):
        """Transcribe the one current reservation, then forget the bytes and text."""
        if not self._serial.acquire(blocking=False):
            raise ASRSessionFault("busy")
        try:
            with self._lock:
                if self._closed:
                    raise ASRSessionFault("unavailable")
                if (type(identity) is not str or type(epoch) is not int
                        or self._prepared != (identity, epoch)):
                    raise ASRSessionFault("stale")
                # Consume only after this call owns the session, so a busy
                # overlap cannot retire a newer reservation.
                self._prepared = None
                seen = epoch
                event = threading.Event()
                self._event = event
                self._state = "rendering"
            try:
                try:
                    transcript = self._transcriber(data, cancel_event=event)
                except ASRError as error:
                    self._settle(seen, event)
                    if error.reason == "cancel":
                        raise ASRSessionFault("cancelled") from None
                    raise
                except ASRSessionFault:
                    self._settle(seen, event)
                    raise
                except Exception:
                    self._settle(seen, event)
                    raise ASRSessionFault("unavailable") from None
                if not _accepted(transcript, data):
                    self._settle(seen, event)
                    raise ASRSessionFault("unavailable")
                self._settle(seen, event)
                return {"status": "asr-transcript", "id": identity, "epoch": seen,
                        "text": transcript.text, "model": transcript.model,
                        "input_hash": transcript.input_hash}
            finally:
                with self._lock:
                    if self._event is event:
                        self._event = None
                    self._state = "idle"
        finally:
            self._serial.release()

    def _settle(self, epoch, event):
        # Leave the cancellable state before publishing. A moved epoch or a set
        # event drops both a late transcript and a late transcriber error.
        with self._lock:
            stale = self._epoch != epoch or event.is_set()
            if self._event is event:
                self._event = None
            self._state = "idle"
        if stale:
            raise ASRSessionFault("cancelled") from None


def _accepted(transcript, data):
    if type(data) is not bytes or type(transcript) is not Transcript:
        return False
    text = transcript.text
    if type(text) is not str or "\x00" in text or not text.strip():
        return False
    try:
        if len(text.encode("utf-8")) > TRANSCRIPT_CAP:
            return False
    except UnicodeError:
        return False
    digest = transcript.input_hash
    return (type(transcript.model) is str and transcript.model == WEIGHT_SHA256
            and type(digest) is str and len(digest) == 64 and all(c in _HEX for c in digest)
            and digest == hashlib.sha256(data).hexdigest())
