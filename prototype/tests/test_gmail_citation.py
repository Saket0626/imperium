"""Synthetic checks for an explicit Gmail part quote. No mailbox or store."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.broker import SourceSnapshot
from imperium.gmail_citation import BASIS, QUOTE_CAP, validate_gmail_citation
from imperium.gmail_message import decode_gmail_message


_IDENTITY = "11111111-1111-4111-8111-111111111111"
_EPOCH = "22222222-2222-4222-8222-222222222222"
_SUCCESS = {"status", "quote", "part"}
_PART = {"path", "decoded_sha256", "quote_start", "quote_end", "api_part_id"}
_REFUSAL = {"status", "reason", "quote", "part"}
_PLANNING = {
    "role", "deadline", "signup", "schedule_eligible", "effects", "time_text",
    "internal_date", "date_relation", "applicability",
}


def _b64(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _plain(text, part_id="0"):
    raw = text.encode("utf-8")
    return {
        "partId": part_id,
        "mimeType": "text/plain",
        "filename": "",
        "body": {"data": _b64(raw), "size": len(raw)},
        "headers": [{"name": "Content-Type", "value": "text/plain; charset=UTF-8"}],
    }


def _resource(payload, **extra):
    message = {
        "id": "msg-1",
        "threadId": "thread-1",
        "internalDate": "1710000000000",
        "payload": payload,
    }
    message.update(extra)
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _snapshot(content, generation=1, epoch=_EPOCH, **overrides):
    fields = {
        "source_id": "message:" + _IDENTITY,
        "content": content,
        "revision": "selected-gmail-message-v1",
        "sha256": hashlib.sha256(content).hexdigest(),
        "grant_id": "message-upload:" + _IDENTITY,
        "generation": generation,
        "store_epoch": epoch,
    }
    fields.update(overrides)
    return SourceSnapshot(**fields)


def _citation(snapshot, part, quote, start, end):
    return {
        "basis": BASIS,
        "source_id": snapshot.source_id,
        "revision": snapshot.revision,
        "grant_generation": snapshot.generation,
        "store_epoch": snapshot.store_epoch,
        "resource_sha256": snapshot.sha256,
        "part_path": part["path"],
        "decoded_sha256": part["decoded_sha256"],
        "quote_start": start,
        "quote_end": end,
        "offset_basis": "decoded-utf8-bytes",
    }


def _at(text, quote):
    raw = text.encode("utf-8")
    start = raw.index(quote.encode("utf-8"))
    return start, start + len(quote.encode("utf-8"))


class GmailCitationTests(unittest.TestCase):
    def test_outer_json_whitespace_does_not_reuse_old_resource_citation(self):
        quote='café complete quoted body'
        raw=_resource(_plain(quote));old=_snapshot(raw)
        part=decode_gmail_message(raw)['texts'][0]
        citation=_citation(old,part,quote,0,len(quote.encode()))
        wrapped=_snapshot(b' \t'+raw+b'\r\n')
        self.assertEqual(validate_gmail_citation(wrapped,citation,quote)['status'],'gmail-citation-refused')
        current=_citation(wrapped,part,quote,0,len(quote.encode()))
        self.assertEqual(validate_gmail_citation(wrapped,current,quote)['status'],'gmail-citation')

    def test_unicode_offsets_use_utf8_bytes(self):
        text = "Reply café today"
        content = _resource(_plain(text))
        snapshot = _snapshot(content)
        decoded = decode_gmail_message(content)
        self.assertEqual(decoded["coverage"], "complete")
        part = decoded["texts"][0]
        start, end = _at(text, "café")
        self.assertEqual(end - start, 5)
        self.assertEqual(len("café"), 4)
        verified = validate_gmail_citation(snapshot, _citation(snapshot, part, "café", start, end), "café")
        self.assertEqual(set(verified), _SUCCESS)
        self.assertEqual(set(verified["part"]), _PART)
        self.assertEqual(verified["quote"], "café")
        self.assertEqual(verified["part"]["quote_start"], start)
        self.assertEqual(verified["part"]["quote_end"], end)
        self.assertEqual(verified["part"]["api_part_id"], "0")
        self.assertEqual(verified["part"]["path"], "payload")
        split = start + len("caf".encode("utf-8")) + 1
        marked = _citation(snapshot, part, "é", split, split + len("é".encode("utf-8")))
        refused = validate_gmail_citation(snapshot, marked, "é")
        self.assertEqual(refused["status"], "gmail-citation-refused")
        self.assertEqual(refused["reason"], "bounds")
        self.assertIsNone(refused["quote"])

    def test_snippet_only_and_forged_quote_are_refused(self):
        body = "Please reply Friday."
        content = _resource(_plain(body), snippet="ONLY-SNIPPET")
        snapshot = _snapshot(content)
        decoded = decode_gmail_message(content)
        self.assertEqual(decoded["snippet"], "ONLY-SNIPPET")
        self.assertEqual(decoded["coverage"], "complete")
        part = decoded["texts"][0]
        start, end = _at(body, "Friday")
        forged = _citation(snapshot, part, "ONLY-SNIPPET", start, start + len("ONLY-SNIPPET".encode()))
        snippet = validate_gmail_citation(snapshot, forged, "ONLY-SNIPPET")
        self.assertEqual(snippet["reason"], "bounds")
        self.assertIsNone(snippet["quote"])
        self.assertNotIn("ONLY-SNIPPET", json.dumps(snippet))
        same_length = _citation(snapshot, part, "Fridax", start, end)
        forged_quote = validate_gmail_citation(snapshot, same_length, "Fridax")
        self.assertEqual(forged_quote["reason"], "bounds")
        self.assertIsNone(forged_quote["quote"])
        verified = validate_gmail_citation(snapshot, _citation(snapshot, part, "Friday", start, end), "Friday")
        self.assertEqual(verified["quote"], "Friday")
        self.assertNotIn("ONLY-SNIPPET", json.dumps(verified))

    def test_hash_path_generation_epoch_and_extra_fields(self):
        content = _resource(_plain("Bring the form."))
        snapshot = _snapshot(content, generation=2)
        part = decode_gmail_message(content)["texts"][0]
        start, end = _at("Bring the form.", "form")
        good = _citation(snapshot, part, "form", start, end)
        self.assertEqual(validate_gmail_citation(snapshot, good, "form")["status"], "gmail-citation")
        hashed = dict(good, resource_sha256="0" * 64)
        self.assertEqual(validate_gmail_citation(snapshot, hashed, "form")["reason"], "hash")
        decoded_hash = dict(good, decoded_sha256="ab" * 32)
        self.assertEqual(validate_gmail_citation(snapshot, decoded_hash, "form")["reason"], "hash")
        broken = _snapshot(content, generation=2, sha256="0" * 64)
        self.assertEqual(validate_gmail_citation(broken, good, "form")["reason"], "hash")
        missing = dict(good, part_path="payload/9")
        self.assertEqual(validate_gmail_citation(snapshot, missing, "form")["reason"], "path")
        stale = dict(good, grant_generation=1)
        self.assertEqual(validate_gmail_citation(snapshot, stale, "form")["reason"], "generation")
        self.assertEqual(validate_gmail_citation(_snapshot(content, generation=0), good, "form")["reason"], "generation")
        flagged = dict(good, grant_generation=True)
        self.assertEqual(validate_gmail_citation(snapshot, flagged, "form")["reason"], "generation")
        moved = dict(good, store_epoch="33333333-3333-4333-8333-333333333333")
        self.assertEqual(validate_gmail_citation(snapshot, moved, "form")["reason"], "epoch")
        extra = dict(good, part_id="0")
        self.assertEqual(validate_gmail_citation(snapshot, extra, "form")["reason"], "citation")
        other_grant = _snapshot(content, generation=2, grant_id="upload:" + _IDENTITY)
        self.assertEqual(validate_gmail_citation(other_grant, good, "form")["reason"], "profile")

    def test_html_and_attachment_partial_coverage_refuses_a_readable_plain_part(self):
        plain = _plain("Visible sentence.", "0")
        html = {
            "partId": "1",
            "mimeType": "text/html",
            "filename": "",
            "body": {"data": _b64(b"<p>Visible sentence.</p>"), "size": len(b"<p>Visible sentence.</p>")},
        }
        mixed = {
            "mimeType": "multipart/mixed",
            "filename": "",
            "body": {},
            "parts": [plain, html],
        }
        content = _resource(mixed)
        decoded = decode_gmail_message(content)
        self.assertEqual(decoded["coverage"], "partial")
        self.assertEqual(decoded["texts"][0]["text"], "Visible sentence.")
        snapshot = _snapshot(content)
        part = decoded["texts"][0]
        start, end = _at(part["text"], "Visible")
        refused = validate_gmail_citation(
            snapshot, _citation(snapshot, part, "Visible", start, end), "Visible")
        self.assertEqual(refused["reason"], "coverage")
        self.assertIsNone(refused["quote"])
        attached = {
            "mimeType": "multipart/mixed",
            "filename": "",
            "body": {},
            "parts": [
                _plain("Visible sentence.", "0"),
                {
                    "partId": "1",
                    "mimeType": "application/pdf",
                    "filename": "sheet.pdf",
                    "body": {"attachmentId": "att-1", "size": 4},
                },
            ],
        }
        attached_content = _resource(attached)
        attached_decoded = decode_gmail_message(attached_content)
        self.assertEqual(attached_decoded["coverage"], "partial")
        attached_snapshot = _snapshot(attached_content)
        attached_part = attached_decoded["texts"][0]
        attached_refused = validate_gmail_citation(
            attached_snapshot,
            _citation(attached_snapshot, attached_part, "Visible", start, end),
            "Visible")
        self.assertEqual(attached_refused["reason"], "coverage")
        self.assertIsNone(attached_refused["part"])

    def test_oversize_quote_and_same_bytes_at_two_explicit_paths(self):
        body = "A" * QUOTE_CAP + "TAILMARKER"
        content = _resource(_plain(body))
        snapshot = _snapshot(content)
        part = decode_gmail_message(content)["texts"][0]
        inside = "A" * QUOTE_CAP
        verified = validate_gmail_citation(
            snapshot, _citation(snapshot, part, inside, 0, QUOTE_CAP), inside)
        encoded = json.dumps(verified)
        self.assertEqual(verified["quote"], inside)
        self.assertNotIn("TAILMARKER", encoded)
        self.assertLess(len(encoded), QUOTE_CAP + 400)
        self.assertTrue(_PLANNING.isdisjoint(verified))
        self.assertTrue(_PLANNING.isdisjoint(verified["part"]))
        over = "A" * (QUOTE_CAP + 1)
        refused = validate_gmail_citation(
            snapshot, _citation(snapshot, part, over, 0, QUOTE_CAP + 1), over)
        self.assertEqual(refused["reason"], "bounds")
        self.assertLess(len(json.dumps(refused)), 120)
        self.assertIsNone(refused["quote"])
        sentence = "Same sentence here."
        paired = {
            "mimeType": "multipart/mixed",
            "filename": "",
            "body": {},
            "parts": [_plain(sentence, "0"), _plain(sentence, "1")],
        }
        paired_content = _resource(paired)
        paired_decoded = decode_gmail_message(paired_content)
        self.assertEqual(paired_decoded["coverage"], "complete")
        paths = [row["path"] for row in paired_decoded["texts"]]
        self.assertEqual(paths, ["payload/0", "payload/1"])
        self.assertEqual(len(paths), len(set(paths)))
        paired_snapshot = _snapshot(paired_content)
        start, end = _at(sentence, sentence)
        results = []
        for row in paired_decoded["texts"]:
            result = validate_gmail_citation(
                paired_snapshot, _citation(paired_snapshot, row, sentence, start, end), sentence)
            self.assertEqual(result["status"], "gmail-citation")
            self.assertEqual(result["quote"], sentence)
            self.assertNotIn("ambiguous", json.dumps(result))
            results.append(result["part"]["path"])
        self.assertEqual(results, paths)

    def test_decoder_paths_stay_unique_and_output_stays_closed(self):
        nested = {
            "mimeType": "multipart/mixed",
            "filename": "",
            "body": {},
            "parts": [
                {
                    "mimeType": "multipart/alternative",
                    "filename": "",
                    "body": {},
                    "parts": [_plain("Left line.", "0.0"), _plain("Right line.", "0.1")],
                },
                _plain("Outer line.", "1"),
            ],
        }
        content = _resource(nested)
        decoded = decode_gmail_message(content)
        self.assertEqual(decoded["coverage"], "complete")
        paths = [row["path"] for row in decoded["texts"]]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(paths, ["payload/0/0", "payload/0/1", "payload/1"])
        snapshot = _snapshot(content)
        part = decoded["texts"][1]
        start, end = _at(part["text"], "Right")
        verified = validate_gmail_citation(
            snapshot, _citation(snapshot, part, "Right", start, end), "Right")
        self.assertEqual(verified["part"]["path"], "payload/0/1")
        self.assertEqual(verified["part"]["api_part_id"], "0.1")
        self.assertLess(len(json.dumps(verified)), 500)
        empty = validate_gmail_citation(snapshot, _citation(snapshot, part, "", start, end), "")
        self.assertEqual(empty["reason"], "quote")
        nulled = validate_gmail_citation(snapshot, _citation(snapshot, part, "R\x00ght", start, end), "R\x00ght")
        self.assertEqual(nulled["reason"], "quote")
        self.assertIsNone(nulled["quote"])
        self.assertEqual(set(nulled), _REFUSAL)

        class Child(SourceSnapshot):
            pass

        child = Child(**{field: getattr(snapshot, field) for field in snapshot.__dataclass_fields__})
        self.assertEqual(validate_gmail_citation(child, _citation(snapshot, part, "Right", start, end), "Right")["reason"], "snapshot")


if __name__ == "__main__":
    unittest.main()
