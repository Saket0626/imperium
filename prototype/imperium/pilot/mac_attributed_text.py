"""Extract the exact string field of a bounded Messages attributed archive."""

from itertools import islice

from ..messages_conversation import _valid_message_text


MAX_TEXT_BYTES = 1024
MAX_ARCHIVE_BYTES = 65536
_MAX_EVENTS = 4096
_ATTRIBUTED_CLASSES = (b"NSAttributedString", b"NSMutableAttributedString")


def decode_attributed_text(data: bytes) -> str:
    if type(data) is not bytes or not 1 <= len(data) <= MAX_ARCHIVE_BYTES:
        return ""
    try:
        from typedstream.archiving import GenericArchivedObject, TypedValue, Unarchiver
        from typedstream.stream import TypedStreamReader
        from typedstream.types.foundation import NSMutableString, NSString
    except ImportError:
        return ""

    try:
        with TypedStreamReader.from_data(data) as reader:
            events = tuple(islice(reader, _MAX_EVENTS + 1))
        if len(events) > _MAX_EVENTS:
            return ""
        root = Unarchiver(iter(events)).decode_single_root()
        if type(root) is not GenericArchivedObject or root.clazz.name not in _ATTRIBUTED_CLASSES:
            return ""
        if not root.contents:
            return ""
        field = root.contents[0]
        if (
            type(field) is not TypedValue
            or field.encoding != b"@"
            or type(field.value)
            not in (
                NSString,
                NSMutableString,
            )
        ):
            return ""
        text = field.value.value
        if _valid_message_text(text, MAX_TEXT_BYTES) and "\x00" not in text and "\ufffc" not in text:
            return text
    except Exception:
        # An unsupported or malformed archive is never interpreted as text.
        pass
    return ""
