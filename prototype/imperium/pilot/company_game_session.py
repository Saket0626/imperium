"""Closed temporary text-only Company game panel boundary; host-owned and RAM-only.

No Store, voice journal, provider, model, network or UI import. The actual
authenticated host supplies its current Company scope, ordinary turn generation,
and eligibility. Panel commands use a separate monotonic game sequence.
"""

from dataclasses import dataclass, field
import math
import re
import threading
import time

from . import company_word_game as game


TURN = "studio-word-game-turn"
REPLY = "studio-word-game-reply"
DISPLAYED = "studio-word-game-displayed"
RESULT = "studio-word-game-result"
RETIRE = "studio-word-game-retire"
RETIRED = "studio-word-game-retired"
MAX_REQUESTS = 256
MAX_REPLY = 420
DISPLAY_TTL = 15.0
_REQUEST = re.compile(r"[a-f0-9]{24}\Z", re.ASCII)
_TURN_KEYS = {"type", "scope", "generation", "panel", "request", "command"}
_ACK_KEYS = {"type", "scope", "generation", "panel", "request", "game_generation", "characters"}
_RETIRE_KEYS = {"type", "scope", "generation", "panel"}


def _number(value):
    return type(value) is int and 0 <= value <= game.MAX_GENERATION


@dataclass(frozen=True)
class HostContext:
    """Current ordinary Studio generation; never derived from a client frame."""

    scope: int
    generation: int
    eligible: bool

    def __post_init__(self):
        if not _number(self.scope) or not _number(self.generation) or type(self.eligible) is not bool:
            raise ValueError("word-game-host-context-invalid")

    @property
    def binding(self):
        return self.scope, self.generation


@dataclass(frozen=True, repr=False)
class _Pending:
    request: str
    delivery: game.GameDelivery = field(repr=False)
    deadline: float


class PanelSession:
    """One authenticated offline browser session only.

    Call sync with every observed host context/eligibility transition and poll
    tick; call retire before ordinary intake, mic/stop/priority, private or
    other panel-changing controls, and close at disconnect/end. No method
    creates a journal turn or touches external work.
    """

    def __init__(self, session_id, *, clock=time.monotonic):
        self._game = game.WordChain(session_id)
        self._session_id = session_id
        self._clock = clock
        self._lock = threading.RLock()
        self._binding: tuple[int, int] | None = None
        self._panel_id: str | None = None
        self._panels: set[str] = set()
        self._pending: _Pending | None = None
        self._requests: set[str] = set()
        self._serial = 0
        self._last_now: float | None = None
        self._closed = False

    def _now(self):
        try:
            now = self._clock()
            if (
                type(now) in (int, float)
                and math.isfinite(now)
                and now >= 0
                and (self._last_now is None or now >= self._last_now)
            ):
                self._last_now = now
                return now
        except Exception:
            pass
        return None

    def _game_context(self, scope):
        return game.GameContext(self._session_id, scope, self._serial, True)

    def engaged(self):
        """Only poll when this local panel has temporary state or a pending literal."""
        with self._lock:
            return not self._closed and self._binding is not None

    def retire(self):
        """Authoritative host retirement; frame carries exact old panel/scope/generation only."""
        with self._lock:
            binding, panel = self._binding, self._panel_id
            self._binding = self._panel_id = None
            self._pending = None
            self._game.retire(self._serial)
            if binding is None or panel is None:
                return None
            return {"type": RETIRED, "scope": binding[0], "generation": binding[1], "panel": panel}

    def sync(self, current):
        """Return one retirement notice on scope, eligibility, time or host change."""
        if type(current) is not HostContext:
            raise ValueError("word-game-host-context-invalid")
        with self._lock:
            now = self._now()
            if self._binding is not None and (
                self._closed
                or not current.eligible
                or self._binding != current.binding
                or now is None
                or (self._pending is not None and now >= self._pending.deadline)
            ):
                return self.retire()
            return None

    def handle(self, value, current, *, profile):
        """Return zero or more closed local frames; no other side effect.

        The caller must supply the freshly authenticated current host context,
        never trust scope or generation copied from value. Recheck that
        context again at actual dispatch if authority could change.
        """
        if type(current) is not HostContext:
            raise ValueError("word-game-host-context-invalid")
        with self._lock:
            frames = []
            retired = self.sync(current)
            if retired is not None:
                frames.append(retired)
            if self._closed or type(value) is not dict:
                return frames
            kind = value.get("type")
            scope, host_generation = value.get("scope"), value.get("generation")
            if not _number(scope) or not _number(host_generation):
                return frames
            assert type(scope) is int and type(host_generation) is int
            binding = scope, host_generation
            panel = value.get("panel")
            if type(panel) is not str or not _REQUEST.fullmatch(panel):
                return frames
            if kind == RETIRE and set(value) == _RETIRE_KEYS:
                if self._binding == binding and self._panel_id == panel:
                    notice = self.retire()
                    if notice is not None:
                        frames.append(notice)
                return frames
            if not current.eligible or binding != current.binding:
                return frames
            request = value.get("request")
            if type(request) is not str or not _REQUEST.fullmatch(request) or request == panel:
                return frames
            if kind == TURN and set(value) == _TURN_KEYS:
                if (
                    self._pending is not None
                    or self._panel_id is not None
                    and self._panel_id != panel
                    or self._panel_id is None
                    and (
                        panel in self._panels or panel in self._requests or len(self._panels) >= MAX_REQUESTS
                    )
                    or request in self._panels
                    or request in self._requests
                    or len(self._requests) >= MAX_REQUESTS
                    or self._serial >= game.MAX_GENERATION
                    or game.command(value["command"]) is None
                    or type(profile) is not str
                    or profile not in ("friend", "butler", "robotic")
                ):
                    return frames
                now = self._now()
                if now is None:
                    return frames
                self._requests.add(request)
                self._panels.add(panel)
                self._panel_id = panel
                self._binding = binding
                self._serial += 1
                session = self._game_context(scope)
                delivery = self._game.prepare(value["command"], session, profile=profile)
                if (
                    delivery is None
                    or not 1 <= len(delivery.text) <= MAX_REPLY
                    or not self._game.presentable(delivery, session)
                ):
                    notice = self.retire()
                    if notice is not None:
                        frames.append(notice)
                    return frames
                self._pending = _Pending(request, delivery, now + DISPLAY_TTL)
                frames.append(
                    {
                        "type": REPLY,
                        "scope": scope,
                        "generation": host_generation,
                        "panel": panel,
                        "request": request,
                        "game_generation": delivery.generation,
                        "text": delivery.text,
                    }
                )
                return frames
            if kind == DISPLAYED and set(value) == _ACK_KEYS:
                pending = self._pending
                if (
                    pending is None
                    or self._binding != binding
                    or self._panel_id != panel
                    or pending.request != request
                    or not _number(value["game_generation"])
                    or value["game_generation"] == 0
                    or pending.delivery.generation != value["game_generation"]
                ):
                    return frames
                if (
                    type(value["characters"]) is not int
                    or value["characters"] != len(pending.delivery.text)
                    or not self._game.complete(pending.delivery, self._game_context(scope))
                ):
                    notice = self.retire()
                    if notice is not None:
                        frames.append(notice)
                    return frames
                self._pending = None
                status = self._game.status()
                frames.append(
                    {
                        "type": RESULT,
                        "scope": scope,
                        "generation": host_generation,
                        "panel": panel,
                        "request": request,
                        "game_generation": pending.delivery.generation,
                        "accepted": True,
                        "active": status["active"],
                        "rounds": status["rounds"],
                    }
                )
            return frames

    def close(self):
        with self._lock:
            self._closed = True
            self._binding = self._pending = self._panel_id = None
            self._requests.clear()
            self._panels.clear()
            self._game.close()
