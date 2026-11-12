"""Parse a selected conversation JSON file into historical records for preview."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import math
import re
from typing import Optional, Tuple

from .broker import database


MAX_EXPORT_BYTES = 16 * 1024 * 1024
MAX_CONVERSATIONS = 5000
MAX_NODES = 10000


class ExportFormatError(ValueError):
    """The selected file is outside the supported conversation export format."""


@dataclass(frozen=True)
class ExportMessage:
    source_id: str
    role: str
    created_at: Optional[float]
    text: str


@dataclass(frozen=True)
class ExportConversation:
    source_id: str
    title: Optional[str]
    created_at: Optional[float]
    messages: Tuple[ExportMessage, ...]


def _unique_fields(fields):
    result = {}
    for key, value in fields:
        if key in result:
            raise ExportFormatError("Duplicate JSON field.")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ExportFormatError("Invalid JSON number.")


def _identifier(value):
    if not isinstance(value, str) or not value or len(value) > 128 or not value.isascii():
        raise ExportFormatError("Invalid conversation or message identifier.")
    return value


def _timestamp(value):
    if value is None:
        return None
    if (type(value) not in (int, float) or not 0 <= value <= 253402300799
            or not math.isfinite(value)):
        raise ExportFormatError("Invalid conversation or message timestamp.")
    return value


def _message(node_id, message):
    if message is None:
        return None
    if not isinstance(message, dict):
        raise ExportFormatError("Invalid conversation message.")
    author = message.get("author")
    role = author.get("role") if isinstance(author, dict) else None
    content = message.get("content")
    if role not in ("user", "assistant") or not isinstance(content, dict):
        return None
    if content.get("content_type") not in ("text", "multimodal_text"):
        return None
    parts = content.get("parts")
    if not isinstance(parts, list):
        raise ExportFormatError("Invalid conversation text parts.")
    text = "\n".join(part for part in parts if isinstance(part, str))
    if not text.strip():
        return None
    return ExportMessage(node_id, role, _timestamp(message.get("create_time")), text)


def _conversation(row):
    if not isinstance(row, dict):
        raise ExportFormatError("Invalid conversation record.")
    source_id = _identifier(row.get("id"))
    title = row.get("title")
    if title is not None and not isinstance(title, str):
        raise ExportFormatError("Invalid conversation title.")
    created_at = _timestamp(row.get("create_time"))
    mapping = row.get("mapping")
    if not isinstance(mapping, dict) or not mapping or len(mapping) > MAX_NODES:
        raise ExportFormatError("Invalid conversation message map.")
    node_id = _identifier(row.get("current_node"))
    seen = set()
    messages = []
    while node_id is not None:
        node = mapping.get(node_id)
        if node_id in seen or not isinstance(node, dict) or "parent" not in node:
            raise ExportFormatError("Invalid conversation branch.")
        seen.add(node_id)
        message = _message(node_id, node.get("message"))
        if message is not None:
            messages.append(message)
        parent = node["parent"]
        node_id = None if parent is None else _identifier(parent)
    return ExportConversation(source_id, title, created_at, tuple(reversed(messages)))


def parse_conversation_export(raw):
    """Return the text on each conversation's active branch, without storage or I/O."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_EXPORT_BYTES:
        raise ExportFormatError("Conversation file is empty or exceeds the import limit.")
    try:
        rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_fields,
                          parse_constant=_reject_constant)
    except ExportFormatError:
        raise
    except (ValueError, RecursionError):
        raise ExportFormatError("Conversation file is not supported JSON.") from None
    if not isinstance(rows, list) or len(rows) > MAX_CONVERSATIONS:
        raise ExportFormatError("Expected an array of conversation records.")
    conversations = tuple(_conversation(row) for row in rows)
    if len({row.source_id for row in conversations}) != len(conversations):
        raise ExportFormatError("Duplicate conversation identifier.")
    return conversations


class ConversationRetentionError(ValueError):
    """A reviewed conversation could not be saved or retrieved."""


def reviewed_conversation_bytes(conversation):
    """Serialize the exact supported text and provenance for a retention review."""
    if (not isinstance(conversation, ExportConversation) or not conversation.messages
            or len(conversation.title or "") > 200
            or any(len(message.text) > 2000 for message in conversation.messages)):
        raise ConversationRetentionError("Full supported text must be available for review.")
    try:
        data = json.dumps(asdict(conversation), ensure_ascii=False, allow_nan=False,
                          sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        raise ConversationRetentionError("Conversation cannot be encoded.") from None
    if len(data) > 65536:
        raise ConversationRetentionError("Conversation exceeds the local retention limit.")
    return data


def historical_preference_candidate(message):
    """Identify an explicit first-person statement for review, without admitting it."""
    text = message["text"].strip()
    return (message["role"] == "user" and text.isprintable()
            and 1 <= len(text.encode("utf-8")) <= 512 and not text.endswith("?")
            and re.fullmatch(r"(?:I prefer |My preference is )\S.*", text, re.IGNORECASE) is not None)


class RetainedConversations:
    """Historical text owned by one local broker state, separate from memory."""

    def __init__(self, broker):
        self.broker = broker
        self.path = broker.root / "retained-conversations.sqlite3"

    @contextmanager
    def _open(self):
        with self.broker.ownership(), database(self.broker.task_path) as state:
            self.broker._require_current(state)
            epoch = state.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
            with database(self.path) as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS conversation_history(
                        epoch TEXT NOT NULL, source_id TEXT NOT NULL, digest TEXT NOT NULL,
                        content BLOB, PRIMARY KEY(epoch, source_id))
                """)
                yield db, epoch

    @staticmethod
    def _retention_plan(db, epoch, source_id, content, digest):
        stored = db.execute(
            "SELECT digest, content FROM conversation_history WHERE epoch=? AND source_id=?",
            (epoch, source_id),
        ).fetchone()
        if stored is None:
            return "retained", None
        previous = stored["content"]
        if previous is None:
            return "excluded", None
        if type(previous) is not bytes or hashlib.sha256(previous).hexdigest() != stored["digest"]:
            raise ConversationRetentionError("The conversation is unavailable.")
        if stored["digest"] == digest:
            return "already-retained", stored["digest"]
        saved, candidate = json.loads(previous), json.loads(content)
        old_messages, new_messages = saved.pop("messages"), candidate.pop("messages")
        if (saved != candidate or len(new_messages) <= len(old_messages)
                or new_messages[:len(old_messages)] != old_messages):
            return "conflict", None
        return "extended", stored["digest"]

    def retention_review(self, conversation):
        content = reviewed_conversation_bytes(conversation)
        digest = hashlib.sha256(content).hexdigest()
        if not self.path.exists():
            return "retained", None, digest
        with self._open() as (db, epoch):
            plan, previous = self._retention_plan(db, epoch, conversation.source_id, content, digest)
        return plan, previous, digest

    def retain(self, conversation, *, reviewed_digest, human_confirmed, previous_digest=None):
        if human_confirmed is not True or not isinstance(reviewed_digest, str) or not reviewed_digest.isascii():
            raise ConversationRetentionError("Explicit conversation approval required.")
        content = reviewed_conversation_bytes(conversation)
        digest = hashlib.sha256(content).hexdigest()
        if not hmac.compare_digest(digest, reviewed_digest):
            raise ConversationRetentionError("The conversation changed after review.")
        with self._open() as (db, epoch):
            db.execute("BEGIN IMMEDIATE")
            plan, previous = self._retention_plan(db, epoch, conversation.source_id, content, digest)
            if plan in {"excluded", "conflict"}:
                raise ConversationRetentionError("The saved conversation cannot be updated.")
            if ((plan == "extended" or previous_digest is not None)
                    and previous != previous_digest):
                raise ConversationRetentionError("The saved conversation changed after review.")
            if plan == "extended":
                db.execute("UPDATE conversation_history SET digest=?, content=? WHERE epoch=? AND source_id=?",
                           (digest, content, epoch, conversation.source_id))
            elif plan == "retained":
                db.execute("INSERT INTO conversation_history VALUES(?,?,?,?)",
                           (epoch, conversation.source_id, digest, content))
        return plan

    @staticmethod
    def _read_revision(db, epoch, source_id, expected_digest):
        row = db.execute(
            "SELECT content, digest FROM conversation_history WHERE epoch=? AND source_id=?",
            (epoch, source_id),
        ).fetchone()
        if (row is None or type(row["content"]) is not bytes
                or hashlib.sha256(row["content"]).hexdigest() != row["digest"]
                or (expected_digest is not None and expected_digest != row["digest"])):
            raise ConversationRetentionError("Conversation is unavailable.")
        return json.loads(row["content"])

    def read(self, source_id, *, expected_epoch=None, expected_digest=None):
        if not self.path.exists():
            raise ConversationRetentionError("Conversation is unavailable.")
        with self._open() as (db, epoch):
            if expected_epoch is not None and expected_epoch != epoch:
                raise ConversationRetentionError("Conversation is unavailable.")
            return self._read_revision(db, epoch, source_id, expected_digest)

    def reaffirm_preference(self, source_id, epoch, digest, index, message):
        from .local_user_memory import LocalUserMemory

        if not historical_preference_candidate(message):
            raise ConversationRetentionError("Historical preference is unavailable.")

        def current(current_epoch):
            if current_epoch != epoch or not self.path.exists():
                return False
            with database(self.path) as db:
                record = self._read_revision(db, epoch, source_id, digest)
                return 0 <= index < len(record["messages"]) and record["messages"][index] == message

        return LocalUserMemory(self.broker).reaffirm_preference(message["text"].strip(), current)

    def list_saved(self, query=None):
        if query is not None:
            if not isinstance(query, str) or not 1 <= len(query.strip()) <= 128:
                raise ConversationRetentionError("Enter a saved-history search up to 128 characters.")
            query = query.strip().casefold()
        if not self.path.exists():
            return None, [], False
        with self._open() as (db, epoch):
            rows = db.execute(
                "SELECT source_id, digest, content FROM conversation_history "
                "WHERE epoch=? AND content IS NOT NULL ORDER BY rowid DESC", (epoch,),
            )
            entries = []
            for row in rows:
                content = row["content"]
                if type(content) is not bytes or hashlib.sha256(content).hexdigest() != row["digest"]:
                    raise ConversationRetentionError("Saved conversation integrity could not be confirmed.")
                record = json.loads(content)
                title = record["title"] or "Untitled conversation"
                matching_index = None
                if query is not None:
                    matching_index = next((index for index, message in enumerate(record["messages"])
                                           if query in message["text"].casefold()), None)
                    if matching_index is None and query not in title.casefold():
                        continue
                if len(entries) == 50:
                    return epoch, entries, True
                entry = {
                    "source_id": row["source_id"], "digest": row["digest"], "title": title,
                    "created_at": record["created_at"], "message_count": len(record["messages"]),
                }
                if query is not None:
                    entry["matching_index"] = matching_index
                entries.append(entry)
            return epoch, entries, False

    def exclude(self, source_id, *, reviewed_digest, human_confirmed, expected_epoch=None):
        if human_confirmed is not True:
            raise ConversationRetentionError("Explicit exclusion approval required.")
        if not self.path.exists():
            raise ConversationRetentionError("Conversation is unavailable.")
        with self._open() as (db, epoch):
            if expected_epoch is not None and expected_epoch != epoch:
                raise ConversationRetentionError("Saved history changed after review.")
            changed = db.execute(
                "UPDATE conversation_history SET content=NULL "
                "WHERE epoch=? AND source_id=? AND digest=? AND content IS NOT NULL",
                (epoch, source_id, reviewed_digest),
            )
            if changed.rowcount != 1:
                raise ConversationRetentionError("Conversation is unavailable or changed.")
