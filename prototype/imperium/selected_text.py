"""Validate caller-supplied selected text. Nothing here opens a path.

human_selected is the caller's UI assertion. It is not authentication and not
proof that a person reviewed the bytes. The filename is a label, not a path
that was opened or checked on disk. The text is untrusted data, never
authority, a grant, or an instruction to this process.

These byte caps describe the pure record only. They do not change the HTTP
body or string limits.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import unicodedata


_NAME_CAP = 120
_CHUNK_CAP = 1024
_TOTAL_CAP = 16384
_CHUNK_COUNT = 16
_REASONS = frozenset({
    "consent", "filename", "filename-bound", "chunks", "chunks-bound", "encoding",
})
_ORIGIN = (
    "caller-supplied selected text; filename and consent assertion "
    "not independently verified"
)


class SelectedTextFault(ValueError):
    """Bounded reason. The message never includes a filename or text bytes."""

    def __init__(self, reason):
        if reason not in _REASONS:
            raise ValueError("unknown selected text reason")
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class SelectedText:
    filename: str
    content: bytes
    sha256: str
    origin: str


def validate_upload(filename, chunks, human_selected):
    """Return a frozen record, or raise SelectedTextFault with a fixed reason."""
    if human_selected is not True:
        raise SelectedTextFault("consent")
    name = _filename(filename)
    content = _content(chunks)
    return SelectedText(
        filename=name,
        content=content,
        sha256=hashlib.sha256(content).hexdigest(),
        origin=_ORIGIN,
    )


def _filename(filename):
    if type(filename) is not str or _forbidden_name(filename):
        raise SelectedTextFault("filename")
    raw = _utf8(filename)
    if not raw:
        raise SelectedTextFault("filename")
    if len(raw) > _NAME_CAP:
        raise SelectedTextFault("filename-bound")
    lowered = filename.lower()
    if lowered.endswith(".txt"):
        stem = filename[:-4]
    elif lowered.endswith(".md"):
        stem = filename[:-3]
    else:
        raise SelectedTextFault("filename")
    if not stem.strip():
        raise SelectedTextFault("filename")
    return filename


def _forbidden_name(filename):
    if "/" in filename or "\\" in filename:
        return True
    return any(unicodedata.category(char) == "Cc" for char in filename)


def _content(chunks):
    if type(chunks) is not list or not 1 <= len(chunks) <= _CHUNK_COUNT:
        raise SelectedTextFault("chunks")
    parts = []
    for chunk in chunks:
        if type(chunk) is not str or not chunk or "\x00" in chunk:
            raise SelectedTextFault("chunks")
        raw = _utf8(chunk)
        if len(raw) > _CHUNK_CAP:
            raise SelectedTextFault("chunks-bound")
        parts.append(raw)
    content = b"".join(parts)
    if len(content) > _TOTAL_CAP:
        raise SelectedTextFault("chunks-bound")
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise SelectedTextFault("encoding") from None
    if not text.strip():
        raise SelectedTextFault("chunks")
    return content


def _utf8(text):
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        raise SelectedTextFault("encoding") from None
