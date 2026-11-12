"""Pure evidence for an allowlisted field of a supplied Assignment snapshot.

This does not establish active grant ownership, requester identity, freshness,
or planning authority. A broker-owned adapter must recheck those boundaries.
"""
import hashlib
import json
import re
import uuid

from .broker import SourceSnapshot
from .canvas_assignment import INPUT_CAP, PROFILE, decode_canvas_assignment


BASIS = "canvas-assignment-field-v1"
REVISION = "selected-canvas-assignment-v1"
POINTERS = frozenset({"/id", "/course_id", "/name", "/due_at", "/unlock_at", "/lock_at",
                      "/updated_at", "/has_overrides", "/published",
                      "/only_visible_to_overrides", "/locked_for_user"})
_KEYS = frozenset({"basis", "profile", "source_id", "revision", "grant_generation",
                   "store_epoch", "resource_sha256", "pointer", "field_sha256"})
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_EPOCH = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")


def _refused(reason):
    return {"status": "refused", "reason": reason}


def canvas_field_evidence(snapshot, pointer):
    """Reparse one bounded snapshot and identify a typed field or its absence."""
    if type(snapshot) is not SourceSnapshot or type(snapshot.content) is not bytes:
        return _refused("snapshot")
    if not 1 <= len(snapshot.content) <= INPUT_CAP:
        return _refused("bounds")
    if type(pointer) is not str or pointer not in POINTERS:
        return _refused("pointer")
    if type(snapshot.source_id) is not str or not snapshot.source_id.startswith("canvas:"):
        return _refused("profile")
    identity = snapshot.source_id[len("canvas:"):]
    try:
        valid_id = str(uuid.UUID(identity)) == identity
    except (ValueError, TypeError, AttributeError):
        valid_id = False
    if (not valid_id or snapshot.grant_id != "canvas-upload:" + identity
            or snapshot.revision != REVISION):
        return _refused("profile")
    if type(snapshot.generation) is not int or snapshot.generation < 1:
        return _refused("generation")
    if type(snapshot.store_epoch) is not str or not _EPOCH.fullmatch(snapshot.store_epoch):
        return _refused("epoch")
    if (type(snapshot.sha256) is not str or not _HEX.fullmatch(snapshot.sha256)
            or hashlib.sha256(snapshot.content).hexdigest() != snapshot.sha256):
        return _refused("hash")
    decoded = decode_canvas_assignment(snapshot.content)
    if decoded.get("status") != "canvas-assignment-snapshot" or decoded.get("profile") != PROFILE:
        return _refused("resource")
    if decoded["resource_sha256"] != snapshot.sha256:
        return _refused("hash")
    field = decoded["fields"][pointer]
    canonical = json.dumps(field, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8")
    citation = {
        "basis": BASIS, "profile": PROFILE, "source_id": snapshot.source_id,
        "revision": snapshot.revision, "grant_generation": snapshot.generation,
        "store_epoch": snapshot.store_epoch, "resource_sha256": snapshot.sha256,
        "pointer": pointer, "field_sha256": hashlib.sha256(canonical).hexdigest(),
    }
    return {"status": "canvas-field-evidence", "field": field, "citation": citation,
            "authority": "supplied-snapshot-only; active grant and student identity not established"}


def validate_canvas_citation(snapshot, citation):
    """Validate exact closed metadata and typed canonical field fingerprint.

    Missing, null and value fields produce different fingerprints. An ID read
    as a JSON integer differs from an exact decimal string even with same digits.
    """
    if type(citation) is not dict or set(citation) != _KEYS:
        return _refused("citation")
    if type(citation["grant_generation"]) is not int:
        return _refused("generation")
    if any(type(citation[name]) is not str for name in _KEYS - {"grant_generation"}):
        return _refused("citation")
    result = canvas_field_evidence(snapshot, citation["pointer"])
    if result["status"] != "canvas-field-evidence":
        return result
    if result["citation"] != citation:
        return _refused("citation-mismatch")
    return result
