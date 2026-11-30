"""Versioned, literal Gmail review details for authenticated native texts.

This is only a presentation codec. It neither admits a native route nor grants
approval. Caller pins VERSION in the immutable proposed action envelope; old
reviews and ineligible payloads retain their existing renderer.
"""

import re
import unicodedata


VERSION = "native-mail-review-v1"
_FIELDS = {
    "gmail.send": {"to", "subject", "body"},
    "gmail.reply": {"to", "subject", "body", "message_id"},
}
_ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\Z")
_MESSAGE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def _plain_line(line):
    # Unusual whitespace, invisible code points, combining/variation marks and
    # bidirectional text use the established quoted renderer instead. Ordinary
    # accents, quotes and punctuation remain readable. Never silently normalize.
    return all(
        char == " "
        or (
            char.isprintable()
            and unicodedata.category(char)[0] not in "CMZ"
            and unicodedata.bidirectional(char) not in {"R", "AL", "AN"}
        )
        for char in line
    ) and (not line or (line[0] != " " and line[-1] != " "))


def details(name, arguments):
    """Return a full readable payload or None (use the previous quoted format).

    The line-prefix is framing, not part of the email. Every line is visibly
    nested, including a blank line. Text resembling the actual approval command
    or another header stays nested inside the email; only the caller's separate
    approval footer is unprefixed. Quotes and backslashes are literal here.
    """
    if name not in _FIELDS or type(arguments) is not dict or set(arguments) != _FIELDS[name]:
        return None
    if any(type(value) is not str for value in arguments.values()):
        return None
    address, subject, body = (arguments[key] for key in ("to", "subject", "body"))
    if not 0 < len(address) <= 254 or not _ADDRESS.fullmatch(address):
        return None
    if not 0 < len(subject) <= 200 or not _plain_line(subject):
        return None
    if not 0 < len(body) <= 16000:
        return None
    lines = body.split("\n")
    if not all(_plain_line(line) for line in lines):
        return None
    if name == "gmail.reply" and not _MESSAGE_ID.fullmatch(arguments["message_id"]):
        return None
    parts = [f"To: {address}", f"Subject: {subject}", "Message:"]
    parts.extend(f"> {line}" if line else ">" for line in lines)
    if name == "gmail.reply":
        parts.append(f"Original message ID: {arguments['message_id']}")
    return "\n".join(parts)


def recover_details(name, text):
    """Reconstruct exact arguments from canonical versioned details, or reject.

    Intended for independent presentation tests and evidence tooling, not to
    obtain outgoing payloads or action authority from a received message.
    """
    if name not in _FIELDS or type(text) is not str:
        return None
    lines = text.split("\n")
    if len(lines) < 4 or not lines[0].startswith("To: ") or not lines[1].startswith("Subject: "):
        return None
    if lines[2] != "Message:":
        return None
    args = {"to": lines[0][4:], "subject": lines[1][9:]}
    block = lines[3:]
    if name == "gmail.reply":
        if not block or not block[-1].startswith("Original message ID: "):
            return None
        args["message_id"] = block.pop()[21:]
    if not block or any(line != ">" and not line.startswith("> ") for line in block):
        return None
    args["body"] = "\n".join(line[2:] if line.startswith("> ") else "" for line in block)
    return args if details(name, args) == text else None
