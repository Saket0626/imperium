"""Synthetic Gmail resource JSON. No mailbox, token, network, or store."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.gmail_message import (
    DECODED_CAP, DEPTH_CAP, FILE_REASONS, HEADER_CAP, INPUT_CAP, INTEGER_DIGIT_CAP,
    JSON_DEPTH_CAP, PART_CAP, PART_REASONS, decode_gmail_message,
)


_KEYS = {
    "status", "coverage", "reason", "resource_sha256", "resource_bytes", "id",
    "thread_id", "internal_date", "history_id", "label_ids", "snippet",
    "size_estimate", "headers", "texts", "unparsed",
}
_TEXT_KEYS = {
    "path", "part_id", "mime_type", "charset", "text", "decoded_sha256",
    "decoded_bytes", "size_claim", "headers",
}


def _b64(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _plain(text, part_id="0", size=True, headers=None, charset="UTF-8"):
    raw = text.encode("utf-8")
    body = {"data": _b64(raw)}
    if size:
        body["size"] = len(raw)
    node = {
        "partId": part_id,
        "mimeType": "text/plain",
        "filename": "",
        "body": body,
        "headers": headers if headers is not None else [
            {"name": "Content-Type", "value": "text/plain; charset=" + charset},
        ],
    }
    return node


def _resource(payload, **extra):
    message = {
        "id": extra.pop("id", "msg-1"),
        "threadId": extra.pop("threadId", "thread-1"),
        "internalDate": extra.pop("internalDate", "1710000000000"),
    }
    if payload is not None:
        message["payload"] = payload
    message.update(extra)
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _reasons(result):
    return [row["reason"] for row in result["unparsed"]]


class GmailMessageTests(unittest.TestCase):
    def test_json_outer_whitespace_preserves_resource_and_decoded_body(self):
        raw=_resource(_plain('  café\ncomplete body  '))
        baseline=decode_gmail_message(raw)
        for padding in (b' ',b'\t\r\n',b' \t\r\n'):
            wrapped=padding+raw+padding
            result=decode_gmail_message(wrapped)
            self.assertEqual(result['status'],'gmail-message')
            self.assertEqual(result['texts'],baseline['texts'])
            self.assertEqual(result['resource_sha256'],hashlib.sha256(wrapped).hexdigest())
            self.assertEqual(result['resource_bytes'],len(wrapped))
            self.assertNotEqual(result['resource_sha256'],baseline['resource_sha256'])
        for padding in (b'\x00',b'\x0b',b'\xef\xbb\xbf','\u00a0'.encode()):
            self.assertEqual(decode_gmail_message(padding+raw)['status'],'gmail-refused')

    def _check(self, result):
        self.assertEqual(set(result), _KEYS)
        self.assertIn(result["coverage"], ("complete", "partial", "refused"))
        for row in result["unparsed"]:
            self.assertIn(row["reason"], PART_REASONS)
            self.assertEqual(set(row), {"path", "reason", "mime_type", "part_id"})
        for row in result["texts"]:
            self.assertEqual(set(row), _TEXT_KEYS)
            for item in row["headers"]:
                self.assertEqual(set(item), {"name", "value", "sha256"})
        for item in result["headers"]:
            self.assertEqual(set(item), {"name", "value", "sha256"})
        dumped = json.dumps(result)
        for banned in ("role", "signup", "obligation", "authentic"):
            self.assertNotIn('"' + banned + '"', dumped)

    def test_unpadded_plain_keeps_exact_bytes_and_resource_hash(self):
        payload = _plain("a")
        payload["body"]["data"] = "YQ"
        payload["body"]["size"] = 1
        payload["headers"] = [
            {"name": "Subject", "value": "brace } here"},
            {"name": "Content-Type", "value": "text/plain; charset=\"UTF-8\""},
            {"name": "From", "value": "Ada <ada@example.test>"},
        ]
        content = _resource(payload, snippet="not the body", historyId="44",
                            labelIds=["INBOX"], sizeEstimate=12)
        result = decode_gmail_message(content)
        self._check(result)
        self.assertEqual(result["status"], "gmail-message")
        self.assertEqual(result["coverage"], "complete")
        self.assertEqual(result["resource_sha256"], hashlib.sha256(content).hexdigest())
        self.assertEqual(result["texts"][0]["text"], "a")
        self.assertEqual(result["texts"][0]["decoded_bytes"], 1)
        self.assertEqual(result["texts"][0]["decoded_sha256"],
                         hashlib.sha256(b"a").hexdigest())
        self.assertEqual(result["texts"][0]["charset"], "utf-8")
        self.assertEqual(result["snippet"], "not the body")
        self.assertEqual([row["text"] for row in result["texts"]], ["a"])
        self.assertEqual(result["internal_date"]["basis"], "unspecified")
        self.assertEqual(result["internal_date"]["milliseconds"], 1710000000000)
        self.assertEqual(result["headers"][0]["value"], "brace } here")
        self.assertEqual(result["headers"][0]["sha256"], hashlib.sha256(
            "Subject\0brace } here".encode("utf-8")).hexdigest())
        spaced = content.replace(b'"id":', b'"id": ', 1)
        other = decode_gmail_message(spaced)
        self._check(other)
        self.assertEqual(other["id"], "msg-1")
        self.assertNotEqual(other["resource_sha256"], result["resource_sha256"])
        self.assertEqual(other["resource_sha256"], hashlib.sha256(spaced).hexdigest())
        longer = _plain("ab")
        longer["body"]["data"] = "YWI"
        longer["body"]["size"] = 2
        full = _plain("abc")
        full["body"]["data"] = "YWJj"
        full["body"]["size"] = 3
        accent = _plain("é")
        for node, text, count in ((longer, "ab", 2), (full, "abc", 3), (accent, "é", 2)):
            decoded = decode_gmail_message(_resource(node))
            self._check(decoded)
            self.assertEqual(decoded["coverage"], "complete")
            self.assertEqual(decoded["texts"][0]["text"], text)
            self.assertEqual(decoded["texts"][0]["decoded_bytes"], count)

    def test_nested_multipart_retains_plain_and_withholds_html_and_attachment(self):
        quoted = "Hello\r\n> earlier line\r\n"
        sibling = "> earlier line\r\n"
        payload = {
            "mimeType": "multipart/mixed",
            "filename": "",
            "body": {},
            "parts": [
                {
                    "partId": "0",
                    "mimeType": "multipart/alternative",
                    "body": {"data": "YQ", "size": 1},
                    "parts": [
                        _plain(quoted, "0.0"),
                        {
                            "partId": "0.1",
                            "mimeType": "text/html",
                            "body": {"data": _b64(b"<img src=\"https://evil.test/pixel\">SECRET-HTML")},
                        },
                    ],
                },
                {
                    "partId": "1",
                    "mimeType": "application/pdf",
                    "filename": "../secret.txt",
                    "body": {
                        "attachmentId": "https://evil.test/attach-secret",
                        "size": 10,
                        "data": _b64(b"SECRET-PDF"),
                    },
                },
                _plain(sibling, "2"),
            ],
        }
        result = decode_gmail_message(_resource(payload))
        self._check(result)
        self.assertEqual(result["coverage"], "partial")
        self.assertEqual([row["text"] for row in result["texts"]], [quoted, sibling])
        self.assertEqual(result["texts"][0]["path"], "payload/0/0")
        self.assertEqual(result["texts"][1]["path"], "payload/2")
        self.assertIn("container-body", _reasons(result))
        self.assertIn("html", _reasons(result))
        self.assertIn("attachment", _reasons(result))
        dumped = json.dumps(result)
        for hidden in ("SECRET-HTML", "SECRET-PDF", "https://evil.test", "../secret.txt"):
            self.assertNotIn(hidden, dumped)

    def test_invalid_encoding_keeps_a_valid_sibling(self):
        payload = {
            "mimeType": "multipart/mixed",
            "body": {},
            "parts": [
                {"mimeType": "text/plain", "body": {"data": "YQ==", "size": 1}},
                {"mimeType": "text/plain", "body": {"data": "A", "size": 1}},
                {"mimeType": "text/plain", "body": {"data": "YR", "size": 1}},
                {"mimeType": "text/plain", "body": {"data": "YQ+", "size": 1}},
                _plain("kept-plain", "4"),
            ],
        }
        result = decode_gmail_message(_resource(payload))
        self._check(result)
        self.assertEqual([row["text"] for row in result["texts"]], ["kept-plain"])
        self.assertEqual(_reasons(result).count("encoding"), 4)
        self.assertEqual(result["coverage"], "partial")

    def test_html_attachment_charset_and_truncated_are_partial(self):
        html = decode_gmail_message(_resource({
            "mimeType": "text/html",
            "body": {"data": _b64("ONLY-HTML".encode()), "size": 9},
        }))
        attached = decode_gmail_message(_resource({
            "mimeType": "text/plain",
            "filename": "note.txt",
            "body": {"data": _b64(b"ONLY-ATTACH"), "size": 11},
        }))
        charset = decode_gmail_message(_resource({
            "mimeType": "text/plain",
            "headers": [{"name": "Content-Type",
                         "value": "text/plain; charset=windows-1252"}],
            "body": {"data": _b64(b"\xe9"), "size": 1},
        }))
        truncated = _plain("UNIQUE-TRUNC")
        truncated["body"]["size"] = len("UNIQUE-TRUNC") + 1
        short = decode_gmail_message(_resource(truncated))
        empty = decode_gmail_message(_resource({
            "mimeType": "multipart/mixed", "body": {}, "parts": [],
        }))
        for result in (html, attached, charset, short, empty):
            self._check(result)
            self.assertEqual(result["status"], "gmail-message")
            self.assertEqual(result["coverage"], "partial")
            self.assertEqual(result["texts"], [])
        self.assertEqual(_reasons(html), ["html"])
        self.assertEqual(_reasons(attached), ["attachment"])
        self.assertEqual(_reasons(charset), ["charset"])
        self.assertEqual(_reasons(short), ["truncated"])
        self.assertEqual(_reasons(empty), ["empty"])
        dumped = json.dumps({"html": html, "attached": attached, "charset": charset,
                              "short": short})
        for hidden in ("ONLY-HTML", "ONLY-ATTACH", "UNIQUE-TRUNC", "\u00e9"):
            self.assertNotIn(hidden, dumped)

    def test_duplicate_headers_and_internal_date_uncertainty(self):
        payload = _plain("body-text")
        payload["headers"] = [
            {"name": "Subject", "value": "First"},
            {"name": "Subject", "value": "Second"},
            {"name": "Received", "value": "one"},
            {"name": "Received", "value": "two"},
            {"name": "Date", "value": "Fri, 01 Jan 1999 00:00:00 +0000"},
            {"name": "Content-Type", "value": "text/plain; charset=UTF-8"},
        ]
        result = decode_gmail_message(_resource(payload))
        self._check(result)
        self.assertEqual(result["coverage"], "partial")
        self.assertEqual([row["text"] for row in result["texts"]], ["body-text"])
        subjects = [item["value"] for item in result["headers"] if item["name"] == "Subject"]
        self.assertEqual(subjects, ["First", "Second"])
        received = [item["value"] for item in result["headers"] if item["name"] == "Received"]
        self.assertEqual(received, ["one", "two"])
        self.assertIn("duplicate-header", _reasons(result))
        self.assertEqual(result["internal_date"]["milliseconds"], 1710000000000)
        self.assertEqual(result["internal_date"]["basis"], "unspecified")
        self.assertNotIn("1999", json.dumps(result["internal_date"]))
        for value in ("nope", "-1", "1.5", "", "10000000000000", None):
            uncertain = decode_gmail_message(_resource(payload, internalDate=value))
            self._check(uncertain)
            self.assertIsNone(uncertain["internal_date"])
            self.assertIn("internal-date", _reasons(uncertain))
            self.assertEqual(uncertain["texts"][0]["text"], "body-text")
        numeric = dict(json.loads(_resource(payload)))
        numeric["internalDate"] = 1710000000000
        from_number = decode_gmail_message(json.dumps(numeric, separators=(",", ":")).encode())
        self._check(from_number)
        self.assertIsNone(from_number["internal_date"])
        self.assertEqual(from_number["texts"][0]["text"], "body-text")
        omitted = dict(json.loads(_resource(payload)))
        del omitted["internalDate"]
        absent = decode_gmail_message(json.dumps(omitted, separators=(",", ":")).encode())
        self._check(absent)
        self.assertIsNone(absent["internal_date"])
        self.assertEqual(absent["texts"][0]["text"], "body-text")

    def test_bounds_depth_parts_input_and_identity(self):
        children = [_plain("kept-" + str(index), str(index)) for index in range(PART_CAP)]
        wide = decode_gmail_message(_resource({
            "mimeType": "multipart/mixed", "body": {}, "parts": children,
        }))
        self._check(wide)
        self.assertEqual(len(wide["texts"]), PART_CAP - 1)
        self.assertEqual(wide["texts"][0]["text"], "kept-0")
        self.assertIn("bounds", _reasons(wide))
        self.assertNotIn("kept-" + str(PART_CAP - 1), json.dumps(wide))
        deep = _plain("DEEP-TEXT", "0")
        for _ in range(DEPTH_CAP + 1):
            deep = {"mimeType": "multipart/mixed", "body": {}, "parts": [deep]}
        hidden = decode_gmail_message(_resource(deep))
        self._check(hidden)
        self.assertEqual(hidden["texts"], [])
        self.assertIn("bounds", _reasons(hidden))
        self.assertNotIn("DEEP-TEXT", json.dumps(hidden))
        held = _plain("x" * DECODED_CAP, "0")
        over = _plain("MARKER-OVER", "1")
        budget = decode_gmail_message(_resource({
            "mimeType": "multipart/mixed", "body": {}, "parts": [held, over],
        }))
        self._check(budget)
        self.assertEqual(len(budget["texts"]), 1)
        self.assertEqual(budget["texts"][0]["decoded_bytes"], DECODED_CAP)
        self.assertNotIn("MARKER-OVER", json.dumps(budget))
        over = decode_gmail_message(b"{" + b"a" * INPUT_CAP)
        self.assertEqual(over["reason"], "bounds")
        self.assertIsNone(over["resource_sha256"])
        self.assertEqual(decode_gmail_message(b"\xff\xfe")["reason"], "encoding")
        self.assertEqual(decode_gmail_message("msg")["reason"], "input")
        framed = decode_gmail_message(b"\x00{\"id\":\"a\"}")
        self.assertEqual(framed["reason"], "framing")
        self.assertEqual(framed["resource_sha256"], hashlib.sha256(b"\x00{\"id\":\"a\"}").hexdigest())
        nested = b"0"
        for _ in range(JSON_DEPTH_CAP + 1):
            nested = b'{"a":' + nested + b"}"
        self.assertEqual(decode_gmail_message(nested)["reason"], "bounds")
        duplicate = _resource(_plain("SECRET-BODY")).replace(
            b'"id":"msg-1"', b'"id":"msg-1","id":"other"', 1)
        refused = decode_gmail_message(duplicate)
        self._check(refused)
        self.assertEqual(refused["reason"], "duplicate-key")
        self.assertNotIn("SECRET-BODY", json.dumps(refused))
        nameless = decode_gmail_message(_resource(_plain("SECRET-BODY"), id="bad id"))
        self._check(nameless)
        self.assertEqual(nameless["reason"], "identity")
        self.assertEqual(nameless["texts"], [])
        self.assertNotIn("SECRET-BODY", json.dumps(nameless))
        self.assertIn(nameless["reason"], FILE_REASONS)

    def test_utf_errors_numbers_and_metadata_stay_bounded(self):
        lone = decode_gmail_message(b"\xff")
        self._check(lone)
        self.assertEqual(lone["status"], "gmail-refused")
        self.assertEqual(lone["reason"], "encoding")
        self.assertEqual(lone["texts"], [])
        payload = _plain("body-text")

        def _ascii(payload, **extra):
            message = {"id": "msg-1", "threadId": "thread-1",
                       "internalDate": "1710000000000", "payload": payload}
            message.update(extra)
            return json.dumps(message, separators=(",", ":")).encode("ascii")

        snippet = decode_gmail_message(_ascii(payload, snippet="\ud800"))
        subject = _plain("body-text")
        subject["headers"] = [
            {"name": "Subject", "value": "\ud800"},
            {"name": "Content-Type", "value": "text/plain; charset=UTF-8"},
        ]
        headed = decode_gmail_message(_ascii(subject))
        dated = decode_gmail_message(_resource(payload, internalDate="\u00b2"))
        wide_date = decode_gmail_message(_resource(payload, internalDate="\uff12"))
        for result in (snippet, headed, dated, wide_date):
            self._check(result)
            self.assertEqual(result["status"], "gmail-message")
            self.assertEqual(result["coverage"], "partial")
            self.assertEqual(result["texts"][0]["text"], "body-text")
        self.assertIsNone(snippet["snippet"])
        self.assertIn("snippet", _reasons(snippet))
        self.assertNotIn("\ud800", json.dumps(headed["headers"]))
        self.assertIn("header", _reasons(headed))
        self.assertIsNone(dated["internal_date"])
        self.assertIsNone(wide_date["internal_date"])
        huge = (b'{"id":"x","threadId":"y","extra":' + b"1" * 5000 + b"}")
        refused = decode_gmail_message(huge)
        self._check(refused)
        self.assertEqual(refused["status"], "gmail-refused")
        self.assertEqual(refused["reason"], "bounds")
        self.assertEqual(refused["texts"], [])
        nineteen = (b'{"id":"x","threadId":"y","payload":{"mimeType":"text/plain",'
                    b'"body":{"data":"YQ","size":1}},"extra":' + b"1" * (INTEGER_DIGIT_CAP + 1)
                    + b"}")
        self.assertEqual(decode_gmail_message(nineteen)["reason"], "bounds")
        for token in (b"NaN", b"Infinity", b"-Infinity", b"1e309"):
            raw = b'{"id":"x","threadId":"y","extra":' + token + b"}"
            nonfinite = decode_gmail_message(raw)
            self._check(nonfinite)
            self.assertEqual(nonfinite["status"], "gmail-refused")
            self.assertEqual(nonfinite["texts"], [])
            self.assertIn(nonfinite["reason"], FILE_REASONS)
        metadata = decode_gmail_message(_resource(
            payload, snippet=1, historyId="\u00b2", labelIds="INBOX",
            sizeEstimate=True, raw="not-parsed", classificationLabelValues=[]))
        self._check(metadata)
        self.assertEqual(metadata["coverage"], "partial")
        self.assertEqual(metadata["texts"][0]["text"], "body-text")
        self.assertIsNone(metadata["snippet"])
        for reason in ("snippet", "history", "labels", "size-estimate", "raw",
                       "classification"):
            self.assertIn(reason, _reasons(metadata))
        flood = _plain("SHOULD-STAY-UNREAD")
        flood["headers"] = [{"name": 1}] * (HEADER_CAP + 40)
        bounded = decode_gmail_message(_resource(flood))
        self._check(bounded)
        self.assertEqual(bounded["texts"], [])
        self.assertEqual(_reasons(bounded).count("header"), HEADER_CAP)
        self.assertEqual(_reasons(bounded).count("header-bound"), 1)
        self.assertLess(len(json.dumps(bounded)), 20000)

    def test_attachment_disposition_withholds_the_subtree(self):
        child = {"mimeType": "text/plain", "body": {"data": "U2VjcmV0"}}
        cases = [
            {"mimeType": "multipart/mixed", "filename": "attachment.eml", "parts": [child]},
            {"mimeType": "multipart/mixed", "body": {"attachmentId": "synthetic-id"},
             "parts": [child]},
            {"mimeType": "multipart/mixed", "body": {}, "parts": [child], "headers": [
                {"name": "Content-Disposition", "value": "attachment"}]},
            dict(child, filename="", headers=[
                {"name": "Content-Disposition", "value": "attachment"}]),
            dict(child, headers=[{"name": "Content-Disposition", "value": "X-custom"}]),
            dict(child, headers=[{"name": "Content-Disposition", "value": "Attachment"}]),
            dict(child, headers=[
                {"name": "Content-Disposition", "value": "inline"},
                {"name": "Content-Disposition", "value": "attachment"},
            ]),
        ]
        for payload in cases:
            result = decode_gmail_message(_resource(payload))
            self._check(result)
            self.assertEqual(result["coverage"], "partial")
            self.assertEqual(result["texts"], [])
            self.assertIn("attachment", _reasons(result))
            dumped = json.dumps(result)
            self.assertNotIn("Secret", dumped)
            self.assertNotIn("synthetic-id", dumped)
            self.assertNotIn("attachment.eml", dumped)
        inline = decode_gmail_message(_resource(dict(child, headers=[
            {"name": "Content-Disposition", "value": "inline; x-unknown=1"},
        ])))
        self._check(inline)
        self.assertEqual(inline["coverage"], "complete")
        self.assertEqual(inline["texts"][0]["text"], "Secret")
        nested = decode_gmail_message(_resource({
            "mimeType": "multipart/mixed",
            "headers": [{"name": "Content-Disposition", "value": "inline"}],
            "body": {},
            "parts": [child],
        }))
        self._check(nested)
        self.assertEqual([row["text"] for row in nested["texts"]], ["Secret"])
        hidden = decode_gmail_message(_resource({
            "mimeType": "multipart/mixed",
            "headers": [{"name": "Received", "value": "synthetic"}] * HEADER_CAP + [
                {"name": "Content-Disposition", "value": "attachment"},
            ],
            "parts": [child],
        }))
        self._check(hidden)
        self.assertEqual(hidden["texts"], [])
        self.assertIn("header-bound", _reasons(hidden))
        self.assertNotIn("Secret", json.dumps(hidden))

    def test_source_has_no_client_or_store(self):
        source = Path(decode_gmail_message.__code__.co_filename).read_text(encoding="utf-8")
        for banned in ("urllib", "socket", "requests", "http.client", "subprocess",
                       "pathlib", "smtplib", "imaplib", "webbrowser", "email.",
                       "html.parser"):
            self.assertNotIn(banned, source)
