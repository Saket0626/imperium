"""A narrow, presentation-only repeat of one completed local conversation reply."""

from dataclasses import dataclass
from hashlib import sha256
import re

from .reply_guard import _is_work_request, _normalized_text
from .presence import current_db


_REPEAT_REQUEST = re.compile(
    r"(?:please,? )?(?:(?:can|could) you )?(?:say that again|repeat that)(?:,? please)?\Z"
)
# The repeat lane is deliberately narrower than ordinary generation. Actual
# receipts/prompts are already excluded by typed host state. This conservative
# additional filter excludes approval-oriented model prose as well.
_WORK_PRESENTATION = re.compile(
    r"\b(?:approv(?:e|ed|al|ing)|receipt|dispatch(?:ed)?|provider[- ](?:accepted|verified)|"
    r"(?:exact|action|task) review|review (?:the )?(?:exact|action|request)|task id|"
    r"(?:action|request|message) (?:queued|submitted|verified|delivered))\b",
    re.I,
)


def requested(text):
    if type(text) is not str:
        return False
    return _REPEAT_REQUEST.fullmatch(" ".join(text.casefold().split()).rstrip(".!? ")) is not None


def ordinary_dialogue(user_text, reply, guarded_reason):
    """Only called from the actual no-action, successful model-plan branch."""
    return bool(
        guarded_reason is None
        and type(reply) is str
        and reply.strip()
        and not _is_work_request(_normalized_text(user_text))
        and not _is_work_request(_normalized_text(reply))
        and not _WORK_PRESENTATION.search(reply)
    )


@dataclass(frozen=True)
class RepeatSource:
    event_id: str
    generation: int
    scope: int
    digest: str
    characters: int
    apply_pronunciations: bool

    @classmethod
    def capture(cls, event_id, generation, scope, reply, apply_pronunciations):
        if type(scope) is not int or type(reply) is not str or not reply.strip():
            return None
        try:
            fingerprint = sha256(reply.encode("utf-8")).hexdigest()
        except UnicodeEncodeError:
            return None
        return cls(event_id, generation, scope, fingerprint, len(reply), apply_pronunciations is True)

    def exact_text(self, db, account_id, session_id):
        """Prove current normal scope and exact latest completed source only.

        The caller verifies the authenticated session/transport/epoch in the
        same local authority boundary. No raw reply is cached separately.
        """
        state = db.execute(
            "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (account_id,)
        ).fetchone()
        if (
            (state and (state["enabled"] or state["muted"]))
            or (state["generation"] if state else 0) != self.scope
            or not current_db(db, account_id, self.event_id)
        ):
            return None
        row = db.execute(
            "SELECT t.state,t.heard,m.content FROM local_voice_turns t "
            "JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.event_id AND m.role='assistant' "
            "JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.event_id "
            "WHERE t.session_id=? AND t.account_id=? AND t.event_id=? AND t.generation=? "
            "AND t.action_id IS NULL AND n.generation=? AND m.journal_reply=0 "
            "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id AND c.event_id=t.event_id) "
            "AND NOT EXISTS(SELECT 1 FROM messages newer WHERE newer.account_id=m.account_id AND newer.id>m.id)",
            (session_id, account_id, self.event_id, self.generation, self.scope),
        ).fetchone()
        if row is None or type(row["content"]) is not str:
            return None
        text = row["content"]
        if (row["state"], row["heard"]) not in {("played", self.characters), ("displayed", 0)}:
            return None
        try:
            exact = len(text) == self.characters and sha256(text.encode("utf-8")).hexdigest() == self.digest
        except UnicodeEncodeError:
            return None
        return text if exact else None
