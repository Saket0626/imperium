"""Provider-facing entry point for authenticated, scoped incoming voice turns."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from threading import Lock


_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,128}")
_MAX_CALL_IDS = 4096


@dataclass(frozen=True)
class VoiceRoute:
    account: str
    caller: str
    profile: str
    business: str | None = None


@dataclass(frozen=True)
class VoiceGrant:
    route: VoiceRoute
    revision: str
    expires_at: datetime


@dataclass(frozen=True)
class VoiceEvent:
    account: str
    caller: str
    call: str
    kind: str
    sequence: int
    transcript: str = ""


@dataclass
class _Call:
    grant: VoiceGrant
    sequence: int
    busy: bool = False


class VoiceCalls:
    """Dispatch turns only to a handler configured for the exact authorized route.

    The verifier authenticates provider events. Authorization is queried for the
    exact account, caller and call and must establish caller identity independently
    of the displayed caller ID. The handler
    must check its supplied fence before releasing audio or performing any work
    that depends on continued authorization. This worker keeps no transcripts.
    """

    def __init__(self, *, verify, authorized, handlers, clock):
        self._verify, self._authorized, self._clock = verify, authorized, clock
        self._handlers = dict(handlers)
        self._calls = {}
        self._closed = set()
        self._lock = Lock()

    def _grant(self, account, caller, call):
        try:
            grant = self._authorized(account, caller, call)
            if type(grant) is not VoiceGrant or type(grant.route) is not VoiceRoute:
                return None
            route = grant.route
            identities = (route.account, route.caller, route.profile, grant.revision)
            if route.business is not None:
                identities += (route.business,)
            if (all(type(value) is str and _ID.fullmatch(value) for value in identities)
                    and (route.account, route.caller) == (account, caller)
                    and callable(self._handlers.get(route))
                    and type(grant.expires_at) is datetime and grant.expires_at.utcoffset() is not None
                    and self._clock() < grant.expires_at):
                return grant
        except Exception:
            pass
        return None

    def receive(self, ingress):
        try:
            event = self._verify(ingress)
        except Exception:
            return "refused"
        if (type(event) is not VoiceEvent
                or not all(type(value) is str and _ID.fullmatch(value) for value in (
                    event.account, event.caller, event.call))
                or type(event.kind) is not str or event.kind not in ("start", "turn", "hangup")
                or type(event.sequence) is not int or not 0 <= event.sequence <= 2**63 - 1
                or type(event.transcript) is not str
                or (event.kind == "turn" and (len(event.transcript) > 8000 or not event.transcript.strip()))
                or (event.kind != "turn" and event.transcript)):
            return "refused"

        key = event.account, event.call
        grant = self._grant(event.account, event.caller, event.call) if event.kind != "hangup" else None
        with self._lock:
            call = self._calls.get(key)
            if event.kind == "start":
                if grant is None or call is not None or key in self._closed:
                    return "refused"
                if len(self._calls) + len(self._closed) >= _MAX_CALL_IDS:
                    return "unavailable"
                self._calls[key] = _Call(grant, event.sequence)
                return "admitted"
            if call is None and event.kind == "hangup":
                if key in self._closed:
                    return "closed"
                if len(self._calls) + len(self._closed) >= _MAX_CALL_IDS:
                    return "unavailable"
                self._closed.add(key)
                return "closed"
            if call is None or call.grant.route.caller != event.caller or event.sequence <= call.sequence:
                return "refused"
            if event.kind == "hangup" or grant != call.grant:
                del self._calls[key]
                self._closed.add(key)
                return "closed" if event.kind == "hangup" else "refused"
            if call.busy:
                return "busy"
            call.sequence, call.busy = event.sequence, True

        def current():
            authorized = self._grant(event.account, event.caller, event.call)
            with self._lock:
                if self._calls.get(key) is not call or not call.busy or call.sequence != event.sequence:
                    return False
                if authorized != call.grant:
                    del self._calls[key]
                    self._closed.add(key)
                    return False
                return True

        try:
            if current():
                self._handlers[call.grant.route](event.transcript, current)
                if current():
                    return "handled"
            return "refused"
        except Exception:
            return "unavailable"
        finally:
            with self._lock:
                call.busy = False
