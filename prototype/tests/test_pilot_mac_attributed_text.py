"""Synthetic typedstream archives with independent text and length expectations."""

from importlib.util import find_spec
import unittest
from unittest.mock import patch

from imperium.pilot.mac_attributed_text import MAX_ARCHIVE_BYTES, decode_attributed_text


HAS_TYPEDSTREAM = find_spec("typedstream") is not None
_ARCHIVE_HEADER = b"\x04\x0bstreamtyped\x81\xe8\x03"
_OBJECT = b"\x84\x01@\x84"
_ATTRIBUTED_CLASS = b"\x84\x84\x12NSAttributedString\x00\x84\x84\x08NSObject\x00\x85"
_STRING_FIELD = b"\x92\x84\x84\x84\x08NSString\x01\x94\x84\x01+"


def _length(size):
    if size < 128:
        return bytes([size])
    return b"\x81" + size.to_bytes(2, "little")


def attributed_archive(text):
    payload = text.encode("utf-8")
    return (
        _ARCHIVE_HEADER
        + _OBJECT
        + _ATTRIBUTED_CLASS
        + _STRING_FIELD
        + _length(len(payload))
        + payload
        + b"\x86\x86"
    )


@unittest.skipUnless(HAS_TYPEDSTREAM, "optional Mac Messages archive reader")
class AttributedTextTests(unittest.TestCase):
    def test_extracts_exact_multibyte_and_long_text(self):
        for text in ("Café ☕️ — 日本語\n  bring tea", "αβγ" * 64, "x" * 1024):
            with self.subTest(size=len(text.encode())):
                self.assertEqual(decode_attributed_text(attributed_archive(text)), text)

    def test_refuses_truncation_extra_values_and_nontext(self):
        archive = attributed_archive("Please keep the whole message.")
        root_string = (
            _ARCHIVE_HEADER
            + _OBJECT
            + b"\x84\x84\x08NSString\x01\x84\x84\x08NSObject\x00\x85\x84\x01+\x02hi\x86"
        )
        for data in (
            b"bplist00",
            archive[:-1],
            archive + b"\x84\x01i\x01",
            root_string,
            attributed_archive("a\ufffcb"),
            attributed_archive("a\x00b"),
            attributed_archive(" "),
            attributed_archive("é" * 513),
            b"0" * (MAX_ARCHIVE_BYTES + 1),
        ):
            with self.subTest(size=len(data)):
                self.assertEqual(decode_attributed_text(data), "")

    def test_refuses_the_entire_archive_when_event_budget_is_exhausted(self):
        with patch("imperium.pilot.mac_attributed_text._MAX_EVENTS", 6):
            self.assertEqual(decode_attributed_text(attributed_archive("Hello")), "")
