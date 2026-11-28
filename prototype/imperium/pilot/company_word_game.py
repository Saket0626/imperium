"""Small optional Company word chain; pure rules and session-only state.

No model, provider, journal, dictionary lookup, telemetry or personal memory.
Only exact explicit game commands are recognized. The host must authenticate
the current local private Company session before offering any game turn.
"""

from dataclasses import dataclass, field
import re
import threading


VERSION = "vance-company-word-chain-v1"
MAX_ROUNDS = 8
MIN_WORD = 2
MAX_WORD = 24
MAX_GENERATION = 2**53 - 1
_PROFILES = frozenset({"butler", "robotic", "friend"})
_SESSION = re.compile(r"[A-Za-z0-9_-]{8,128}\Z", re.ASCII)
_START = re.compile(r"short +game", re.ASCII | re.IGNORECASE)
_STOP = re.compile(r"game +stop", re.ASCII | re.IGNORECASE)
_WORD = re.compile(r"(?ai:game +word)(?: +(\S{1,2000}))?")
_LETTERS = re.compile(r"[A-Za-z]{2,24}\Z", re.ASCII)

# Small original list of common English response words. This is not a
# dictionary, frequency database, language classifier or learned vocabulary.
# The stable order determines choices; style never changes game facts.
_WORDS = {
    "a": ("apple", "anchor", "animal", "almond"),
    "b": ("bird", "bread", "berry", "bamboo"),
    "c": ("cloud", "cat", "candle", "carrot"),
    "d": ("daisy", "drum", "door", "dolphin"),
    "e": ("eagle", "earth", "elm", "engine"),
    "f": ("flower", "forest", "fox", "feather"),
    "g": ("garden", "goat", "grape", "globe"),
    "h": ("harbor", "heart", "house", "honey"),
    "i": ("island", "ink", "ice", "iris"),
    "j": ("jar", "jacket", "jelly", "jungle"),
    "k": ("kite", "kettle", "koala", "key"),
    "l": ("leaf", "lemon", "lake", "lantern"),
    "m": ("map", "mountain", "melon", "marble"),
    "n": ("nest", "needle", "night", "nut"),
    "o": ("orange", "ocean", "owl", "olive"),
    "p": ("peach", "pencil", "planet", "paper"),
    "q": ("quilt", "quartz", "queen", "quiet"),
    "r": ("river", "rose", "rabbit", "rain"),
    "s": ("star", "shell", "stone", "sparrow"),
    "t": ("tiger", "tree", "table", "tulip"),
    "u": ("umbrella", "urn", "unicorn", "ukulele"),
    "v": ("violet", "valley", "vase", "vine"),
    "w": ("willow", "wave", "whale", "water"),
    "x": ("xylophone", "xylem", "xenon"),
    "y": ("yarn", "yogurt", "yak", "yellow"),
    "z": ("zebra", "zero", "zipper", "zinc"),
}


@dataclass(frozen=True)
class GameCommand:
    kind: str
    word: str | None = field(default=None, repr=False)


def command(text):
    """Return a command only for the closed explicit syntax.

    Mixed/ordinary requests (including multiword additions) are never game
    commands. A single non-English or oversized token within the explicit
    syntax gets a private rule clarification, not silently transliterated.
    """
    if type(text) is not str or not 1 <= len(text) <= 2000:
        return None
    value = text.strip(" ")
    # One terminal sentence mark is tolerated for text/transcription. It is
    # not part of the word; internal punctuation and all non-ASCII are invalid.
    if value.endswith((".", "!", "?")):
        value = value[:-1].rstrip(" ")
    if _START.fullmatch(value):
        return GameCommand("start")
    if _STOP.fullmatch(value):
        return GameCommand("stop")
    match = _WORD.fullmatch(value)
    if match is None:
        return None
    word = match[1]
    if word is None or not _LETTERS.fullmatch(word):
        return GameCommand("invalid-word")
    return GameCommand("word", word.lower())


@dataclass(frozen=True)
class GameContext:
    """Host-authenticated current session and Company scope, not owner text."""

    session_id: str = field(repr=False)
    scope: int
    generation: int
    eligible: bool

    def __post_init__(self):
        if (
            type(self.session_id) is not str
            or not _SESSION.fullmatch(self.session_id)
            or type(self.scope) is not int
            or not 0 <= self.scope <= MAX_GENERATION
            or type(self.generation) is not int
            or not 0 <= self.generation <= MAX_GENERATION
            or type(self.eligible) is not bool
        ):
            raise ValueError("word-game-context-invalid")


@dataclass(frozen=True, repr=False)
class _State:
    next_letter: str
    used: frozenset[str]
    rounds: int


@dataclass(frozen=True, repr=False)
class _Transition:
    state: _State | None
    reply: str


def _style(profile, *, butler, robotic, friend):
    if profile == "butler":
        return butler
    if profile == "robotic":
        return robotic
    return friend


def _rules(profile):
    return _style(
        profile,
        butler=(
            "Certainly. I'll begin with moon. Your word starts with N. Say Game word followed by one "
            "English word, 2 to 24 letters, A to Z. I'll check letters and repeats, not a dictionary. "
            "We can play up to eight turns; say Game stop whenever you wish."
        ),
        robotic=(
            "Word chain: moon. Next letter: N. Say Game word followed by one A to Z word, 2 to 24 "
            "letters. Letter and reuse checks only, not dictionary verification. Eight turns maximum. "
            "Game stop exits."
        ),
        friend=(
            "Let's play a little word chain. I'll start with moon; your word begins with N. "
            "Say Game word and one English word, 2 to 24 letters, A to Z. I'll check letters and repeats, "
            "not a dictionary. Up to eight turns, and Game stop ends it whenever you like."
        ),
    )


def reduce(state, request, profile):
    """Deterministic transition. No state is mutated or allocated outside RAM."""
    if type(request) is not GameCommand or type(profile) is not str or profile not in _PROFILES:
        raise ValueError("word-game-request-invalid")
    if type(request.kind) is not str or request.kind not in {"start", "stop", "word", "invalid-word"}:
        raise ValueError("word-game-request-invalid")
    if request.kind == "word":
        if type(request.word) is not str or not _LETTERS.fullmatch(request.word):
            raise ValueError("word-game-request-invalid")
        word = request.word.lower()
    else:
        if request.word is not None:
            raise ValueError("word-game-request-invalid")
        word = None
    if state is not None and (
        type(state) is not _State
        or type(state.next_letter) is not str
        or not re.fullmatch("[a-z]", state.next_letter)
        or type(state.rounds) is not int
        or not 0 <= state.rounds < MAX_ROUNDS
        or type(state.used) is not frozenset
        or len(state.used) != 1 + state.rounds * 2
        or "moon" not in state.used
        or any(type(w) is not str or not _LETTERS.fullmatch(w) or w != w.lower() for w in state.used)
    ):
        raise ValueError("word-game-state-invalid")
    if request.kind == "start":
        return _Transition(_State("n", frozenset({"moon"}), 0), _rules(profile))
    if request.kind == "stop":
        if state is None:
            return _Transition(
                None,
                _style(
                    profile,
                    butler="There is no game underway.",
                    robotic="No game running.",
                    friend="No game going right now.",
                ),
            )
        return _Transition(
            None,
            _style(
                profile,
                butler="Of course. We'll leave the game here.",
                robotic="Game stopped.",
                friend="Okay, let's leave it there.",
            ),
        )
    if state is None:
        return _Transition(
            None,
            _style(
                profile,
                butler="There isn't a game underway. Say Short game if you'd like to begin.",
                robotic="No game running. Short game starts one.",
                friend="We're not in a game right now. Say Short game if you want to start one.",
            ),
        )
    letter = state.next_letter.upper()
    if request.kind == "invalid-word":
        return _Transition(
            state,
            _style(
                profile,
                butler=f"Please use one A to Z word, 2 to 24 letters, beginning with {letter}.",
                robotic=f"Use 2 to 24 letters, A to Z. Next letter: {letter}.",
                friend=f"One word, 2 to 24 letters, A to Z. It starts with {letter}.",
            ),
        )
    assert word is not None
    if word[0] != state.next_letter:
        return _Transition(
            state,
            _style(
                profile,
                butler=f"That word needs to begin with {letter}. Please try another if you wish.",
                robotic=f"Wrong starting letter. Next letter: {letter}.",
                friend=f"That one needs to start with {letter}. You can try another or stop.",
            ),
        )
    if word in state.used:
        return _Transition(
            state,
            _style(
                profile,
                butler=f"We have used that word already. Another beginning with {letter}, if you wish.",
                robotic=f"Word already used. Next letter: {letter}.",
                friend=f"We've used that one. Another beginning with {letter}, or Game stop.",
            ),
        )
    used = state.used | {word}
    candidate = next((item for item in _WORDS[word[-1]] if item not in used), None)
    if candidate is None:
        end = word[-1].upper()
        return _Transition(
            None,
            _style(
                profile,
                butler=f"I have no unused word beginning with {end} in my small list. A good place to finish.",
                robotic=f"No unused {end} word in my list. Game complete.",
                friend=f"I'm out of {end} words in this little list. Let's leave it there.",
            ),
        )
    rounds = state.rounds + 1
    if rounds == MAX_ROUNDS:
        return _Transition(
            None,
            _style(
                profile,
                butler=f"I shall finish with {candidate}. That's our eight turns. Thank you for playing.",
                robotic=f"{candidate.capitalize()}. Eight turns complete. Game ended.",
                friend=f"I'll finish with {candidate}. That's eight turns. Thanks for playing.",
            ),
        )
    next_letter = candidate[-1]
    return _Transition(
        _State(next_letter, used | {candidate}, rounds),
        _style(
            profile,
            butler=f"My word is {candidate}. Your next word starts with {next_letter.upper()}.",
            robotic=f"{candidate.capitalize()}. Next letter: {next_letter.upper()}.",
            friend=f"{candidate.capitalize()}. Your turn: {next_letter.upper()}.",
        ),
    )


@dataclass(frozen=True, eq=False, repr=False)
class GameDelivery:
    """One ephemeral exact literal; identity of the object is its ACK fence."""

    scope: int
    generation: int
    text: str = field(repr=False)


class WordChain:
    """One local session, strictly current Company scope, no journal.

    The host serializes actual intake and supplies an authenticated GameContext
    for this exact delivery. Sequential new turn generations are valid, but
    interruption/ordinary intake must retire state. Only full presentation
    commits the next game position. A skipped or interrupted response cannot
    silently advance the game.
    """

    def __init__(self, session_id):
        if type(session_id) is not str or not _SESSION.fullmatch(session_id):
            raise ValueError("word-game-session-invalid")
        self._session_id = session_id
        self._scope: int | None = None
        self._generation = -1
        self._state: _State | None = None
        self._pending: GameDelivery | None = None
        self._proposed: _State | None = None
        self._closed = False
        self._lock = threading.RLock()

    def _clear(self):
        self._scope = None
        self._state = self._proposed = None
        self._pending = None

    def prepare(self, text, context, *, profile="friend"):
        """Observe one exact current intake; ordinary turns return None."""
        if type(context) is not GameContext or type(profile) is not str or profile not in _PROFILES:
            raise ValueError("word-game-context-invalid")
        request = command(text)
        with self._lock:
            # Stale/foreign callbacks cannot advance or retire a newer game.
            if (
                self._closed
                or context.session_id != self._session_id
                or context.generation <= self._generation
            ):
                return None
            self._generation = context.generation
            if not context.eligible or request is None:
                self._clear()
                return None
            if context.scope != self._scope or self._pending is not None:
                # An unacknowledged assistant move may not become the basis for
                # the next move. Explicit start can create a fresh game.
                self._clear()
            self._scope = context.scope
            transition = reduce(self._state, request, profile)
            delivery = GameDelivery(context.scope, context.generation, transition.reply)
            self._pending, self._proposed = delivery, transition.state
            return delivery

    def presentable(self, delivery, context):
        """Current exact pending literal; no state commit from a read."""
        with self._lock:
            if (
                type(context) is GameContext
                and type(delivery) is GameDelivery
                and delivery is self._pending
                and context.session_id == self._session_id
                and context.generation >= self._generation
                and (
                    not context.eligible
                    or context.scope != self._scope
                    or context.generation != self._generation
                )
            ):
                # A host-observed current scope/mute/new generation retires
                # an unacknowledged move. A stale or foreign ACK cannot.
                self._clear()
                return False
            return bool(
                not self._closed
                and type(context) is GameContext
                and type(delivery) is GameDelivery
                and delivery is self._pending
                and context.session_id == self._session_id
                and context.scope == self._scope == delivery.scope
                and context.generation == self._generation == delivery.generation
                and context.eligible
            )

    def complete(self, delivery, context):
        """One exact full text display or fully heard host acknowledgment."""
        with self._lock:
            if not self.presentable(delivery, context):
                return False
            self._state = self._proposed
            self._pending = self._proposed = None
            return True

    def retire(self, generation):
        """Actual host interruption/scope/mute/control fence; never replay."""
        if type(generation) is not int or not 0 <= generation <= MAX_GENERATION:
            raise ValueError("word-game-generation-invalid")
        with self._lock:
            if self._closed or generation < self._generation:
                return False
            self._generation = generation
            self._clear()
            return True

    def close(self):
        with self._lock:
            self._closed = True
            self._clear()

    def status(self):
        """Private transient operational view, no words or identifiers."""
        with self._lock:
            return {
                "active": self._state is not None,
                "awaiting_delivery": self._pending is not None,
                "rounds": self._state.rounds if self._state is not None else 0,
                "closed": self._closed,
                "version": VERSION,
            }
