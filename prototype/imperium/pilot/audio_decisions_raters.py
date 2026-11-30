"""Blinded, opt-in human rater intake for the fixed Audio Decisions rubric.

No provider call or human-rating synthesis. Input rows remain ephemeral;
export/grade is explicit and summaries omit IDs, conditions and raw votes.
"""

from dataclasses import dataclass, field
from hashlib import sha256
from importlib.resources import files
import base64
import json
from pathlib import Path
import re
from statistics import mean
from typing import NoReturn, Sequence

from . import audio_decisions as decisions, voice_evaluation

VERSION = "vance-audio-decisions-rater-v1"
PROVENANCE = "synthetic input and analysis cues; complete loopback WebSocket audio from Vosk and Windows SAPI"
PAGE = "audio-decisions-rater.html"
LIMIT = 131072
MAX_RATERS = 20
ID = re.compile(r"[a-f0-9]{24}\Z")
SCALES = {
    "interruption": 1,
    "rush": 4,
    "patience": 4,
    "conversational_fit": 4,
    "felt_listened_to": 4,
    "comfort": 4,
    "bad_adaptation": 1,
    "work_supported": 1,
}
FIELDS = tuple(SCALES)


def _fail(code) -> NoReturn:
    raise ValueError("decision-rater-" + code)


def _id(value):
    return type(value) is str and ID.fullmatch(value) is not None


def _load(raw):
    try:
        return json.loads(raw, object_pairs_hook=decisions._unique, parse_constant=decisions._reject_constant)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        _fail("json-invalid")


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


@dataclass(frozen=True)
class BlindPair:
    pair_id: str = field(repr=False)
    title: str
    task: str
    clips: tuple[decisions.FixtureClip, decisions.FixtureClip] = field(repr=False)

    def __post_init__(self):
        if (
            not _id(self.pair_id)
            or type(self.title) is not str
            or not 0 < len(self.title) <= 120
            or type(self.task) is not str
            or not 0 < len(self.task) <= 1000
            or type(self.clips) is not tuple
            or len(self.clips) != 2
            or any(type(c) is not decisions.FixtureClip for c in self.clips)
            or self.clips[0].clip_id == self.clips[1].clip_id
        ):
            _fail("pair-invalid")

    def public(self):
        return {
            "id": self.pair_id,
            "title": self.title,
            "task": self.task,
            "variants": [
                {"id": c.clip_id, "label": label, "sha256": c.clip_sha256, "duration_ms": c.duration_ms}
                for c, label in zip(self.clips, ("A", "B"), strict=True)
            ],
        }


@dataclass(frozen=True)
class BlindManifest:
    bundle_id: str = field(repr=False)
    pairs: tuple[BlindPair, ...] = field(repr=False)

    def __post_init__(self):
        if (
            not _id(self.bundle_id)
            or type(self.pairs) is not tuple
            or not 1 <= len(self.pairs) <= 32
            or any(type(p) is not BlindPair for p in self.pairs)
            or len({p.pair_id for p in self.pairs}) != len(self.pairs)
        ):
            _fail("manifest-invalid")
        clips = [c for p in self.pairs for c in p.clips]
        if any(c.bundle_id != self.bundle_id for c in clips) or len({c.clip_id for c in clips}) != len(clips):
            _fail("manifest-invalid")

    def public(self):
        return {
            "version": VERSION,
            "bundle_id": self.bundle_id,
            "rubric_sha256": decisions.RUBRIC_SHA256,
            "rubric": decisions.question_request(),
            "pairs": [p.public() for p in self.pairs],
        }

    @property
    def digest(self):
        return sha256(_encode(self.public())).hexdigest()

    @property
    def clips(self):
        return {c.clip_id: c for p in self.pairs for c in p.clips}


def verified_manifest(root):
    """Reuse the existing sealed synthetic player and exact A/B ordering.

    No private condition mapping is returned or included in the second player.
    This initial lane accepts the exact authored synthetic source provenance.
    """
    try:
        root = Path(root).absolute()
        if root.resolve() != root or root.is_symlink():
            _fail("source-invalid")
        key = voice_evaluation.verify(root)
        if (
            key.get("evidence") != PROVENANCE
            or any(key.get(k) != 0 for k in ("external_writes", "new_model_calls", "live_provider_calls"))
            or key.get("sample_rate") != 16000
        ):
            _fail("source-invalid")
        html = (root / "listener/index.html").read_bytes()
        if len(html) > 96_000_000:
            _fail("source-invalid")
        match = re.search(rb'<script id="data" type="application/json">(.*?)</script>', html, flags=re.DOTALL)
        if not match:
            _fail("source-invalid")
        public = _load(match[1])
        if (
            public.get("bundle_id") != key["bundle_id"]
            or public.get("version") != voice_evaluation.VERSION
            or type(public.get("pairs")) is not list
        ):
            _fail("source-invalid")
        indexed = {r["id"]: r for r in key["clips"]}
        pairs = []
        seen = set()
        for p in public["pairs"]:
            if (
                type(p) is not dict
                or set(p) != {"id", "title", "task", "variants"}
                or type(p["variants"]) is not list
                or len(p["variants"]) != 2
            ):
                _fail("source-invalid")
            clips = []
            for v, label in zip(p["variants"], ("A", "B"), strict=True):
                if type(v) is not dict or set(v) != {"id", "label"} or v["label"] != label or v["id"] in seen:
                    _fail("source-invalid")
                r = indexed[v["id"]]
                seen.add(v["id"])
                if (
                    r["pair"] != p["id"]
                    or r.get("clip_format") == "wire-timeline"
                    or r["input_samples"] <= 0
                    or r["reply_samples"] <= 0
                    or r["authored_gap_ms"] not in {600, 800}
                ):
                    _fail("source-invalid")
                duration = (r["samples"] * 1000 + 15999) // 16000
                clips.append(decisions.FixtureClip(key["bundle_id"], r["id"], r["sha256"], duration, True))
            pairs.append(BlindPair(p["id"], p["title"], p["task"], (clips[0], clips[1])))
        if seen != set(indexed):
            _fail("source-invalid")
        return BlindManifest(key["bundle_id"], tuple(pairs))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        raise ValueError("decision-rater-source-invalid") from None


def build_page(root):
    """Write only a sibling HTML; keep existing sealed audio and player unchanged."""
    root = Path(root).absolute()
    manifest = verified_manifest(root)
    resources = files("imperium.pilot").joinpath("voice_lab")
    markup = resources.joinpath("decision-rater.html").read_text(encoding="utf-8")
    script = resources.joinpath("decision-rater.js").read_text(encoding="utf-8")
    public = manifest.public() | {"manifest_sha256": manifest.digest}
    data = (
        _encode(public)
        .decode("utf-8")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    replacements = {
        "__DATA__": data,
        "__SCRIPT_HASH__": base64.b64encode(sha256(script.encode()).digest()).decode(),
        "__SCRIPT__": script,
    }
    if any(markup.count(marker) != 1 for marker in replacements):
        _fail("template-invalid")
    built = re.sub(r"__DATA__|__SCRIPT_HASH__|__SCRIPT__", lambda m: replacements[m.group()], markup).encode()
    path = root / "listener" / PAGE
    if path.is_symlink() or path.resolve() != path:
        _fail("output-invalid")
    if path.exists():
        if path.read_bytes() != built:
            _fail("existing-page-changed")
    else:
        with path.open("xb") as f:
            f.write(built)
    return path


@dataclass(frozen=True)
class _Row:
    clip: decisions.FixtureClip = field(repr=False)
    values: tuple[int | None, ...] = field(repr=False)


@dataclass(frozen=True)
class RaterPanel:
    manifest: BlindManifest = field(repr=False)
    source: str
    submissions: tuple[tuple[_Row, ...], ...] = field(repr=False)

    def __post_init__(self):
        if (
            type(self.manifest) is not BlindManifest
            or type(self.source) is not str
            or self.source not in {"human-self-report", "fixture"}
            or type(self.submissions) is not tuple
            or not 1 <= len(self.submissions) <= MAX_RATERS
        ):
            _fail("panel-invalid")
        clips = self.manifest.clips
        for subset in self.submissions:
            if type(subset) is not tuple or not 1 <= len(subset) <= len(clips):
                _fail("panel-invalid")
            seen = set()
            for row in subset:
                if (
                    type(row) is not _Row
                    or type(row.clip) is not decisions.FixtureClip
                    or clips.get(row.clip.clip_id) != row.clip
                    or row.clip.clip_id in seen
                    or type(row.values) is not tuple
                    or len(row.values) != len(FIELDS)
                    or any(
                        v is not None and (type(v) is not int or not 0 <= v <= SCALES[k])
                        for v, k in zip(row.values, FIELDS, strict=True)
                    )
                ):
                    _fail("panel-invalid")
                seen.add(row.clip.clip_id)
            if any(sum(c.clip_id in seen for c in p.clips) == 1 for p in self.manifest.pairs):
                _fail("panel-invalid")


def import_ratings(manifest, documents, *, source):
    """Explicit local-only import. Human means self-reported, never verified hearing."""
    if (
        type(manifest) is not BlindManifest
        or type(documents) is not tuple
        or not 1 <= len(documents) <= MAX_RATERS
        or type(source) is not str
        or source not in {"human-self-report", "fixture"}
    ):
        _fail("import-invalid")
    clips = manifest.clips
    ids = set()
    submissions = []
    for raw in documents:
        if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
            _fail("import-invalid")
        value = _load(raw)
        if (
            type(value) is not dict
            or set(value)
            != {
                "version",
                "bundle_id",
                "manifest_sha256",
                "rubric_sha256",
                "rater_id",
                "consent",
                "self_reported_listening",
                "ratings",
            }
            or value["version"] != VERSION
            or value["bundle_id"] != manifest.bundle_id
            or value["manifest_sha256"] != manifest.digest
            or value["rubric_sha256"] != decisions.RUBRIC_SHA256
            or not _id(value["rater_id"])
            or value["rater_id"] in ids
            or value["consent"] is not True
            or value["self_reported_listening"] is not True
            or type(value["ratings"]) is not list
            or not 0 < len(value["ratings"]) <= len(clips)
        ):
            _fail("provenance-invalid")
        ids.add(value["rater_id"])
        seen = set()
        rows = []
        for r in value["ratings"]:
            if (
                type(r) is not dict
                or set(r) != {"clip_id", "clip_sha256", "playback_completed", *FIELDS}
                or not _id(r["clip_id"])
                or r["clip_id"] in seen
                or r["clip_id"] not in clips
                or r["clip_sha256"] != clips[r["clip_id"]].clip_sha256
                or r["playback_completed"] is not True
            ):
                _fail("clip-invalid")
            selected = clips[r["clip_id"]]
            seen.add(selected.clip_id)
            values = tuple(r[k] for k in FIELDS)
            if any(
                v is not None and (type(v) is not int or not 0 <= v <= SCALES[k])
                for v, k in zip(values, FIELDS, strict=True)
            ):
                _fail("rating-invalid")
            rows.append(_Row(selected, values))
        if any(sum(c.clip_id in seen for c in p.clips) == 1 for p in manifest.pairs):
            _fail("pair-incomplete")
        submissions.append(tuple(rows))
    return RaterPanel(manifest, source, tuple(submissions))


def _report(panel):
    if type(panel) is not RaterPanel:
        _fail("panel-invalid")
    rows = [r for subset in panel.submissions for r in subset]
    return rows, {
        "version": VERSION,
        "rubric_sha256": decisions.RUBRIC_SHA256,
        "rating_source": panel.source,
        "raters": len(panel.submissions),
        "rated_pairs": len(rows) // 2,
        "rated_clips": len({r.clip for r in rows}),
        "self_reported_human_clip_rows": len(rows) if panel.source == "human-self-report" else 0,
        "automated_fixture_clip_rows": len(rows) if panel.source == "fixture" else 0,
        "verified_human_hearing": False,
        "real_provider_calls": 0,
        "arm_mapping_revealed": False,
    }


def summarize(panel):
    rows, report = _report(panel)
    summary = {}
    for pos, k in enumerate(FIELDS):
        present = [r for r in rows if r.values[pos] is not None]
        count = len({r.clip for r in present})
        summary[k] = {
            "scorable_rows": len(present),
            "unscorable_rows": len(rows) - len(present),
            "scorable_clips": count,
            "scale_max_index": SCALES[k],
            "mean_index": mean(r.values[pos] for r in present) if count >= 2 else None,
        }
    return report | {
        "dimensions": summary,
        "acceptance": "not established: self-report/fixture evidence only; no live Hume or real action assessment",
    }


def compare_to_synthetic(panel, evaluations):
    """Compare only separately supplied ephemeral synthetic distributions; no unblinding."""
    rows, report = _report(panel)
    if (
        type(evaluations) is not tuple
        or not 1 <= len(evaluations) <= 64
        or any(
            type(e) is not decisions.EphemeralEvaluation
            or e.provider != decisions.PROVIDER
            or e.rubric_sha256 != decisions.RUBRIC_SHA256
            for e in evaluations
        )
    ):
        _fail("comparison-invalid")
    by_clip = {e.clip: e for e in evaluations}
    if len(by_clip) != len(evaluations) or set(by_clip) != {r.clip for r in rows}:
        _fail("comparison-mismatch")
    dimensions = {}
    for pos, k in enumerate(decisions.DIMENSIONS):
        tv = []
        delta = []
        votes = 0
        for clip, e in by_clip.items():
            observed = [r.values[pos] for r in rows if r.clip == clip and r.values[pos] is not None]
            if not observed:
                continue
            shares = tuple(observed.count(i) / len(observed) for i in range(SCALES[k] + 1))
            predicted = e.shares[pos]
            votes += len(observed)
            tv.append(sum(abs(a - b) for a, b in zip(shares, predicted, strict=True)) / 2)
            delta.append(
                abs(sum(i * (a - b) for i, (a, b) in enumerate(zip(shares, predicted, strict=True))))
            )
        dimensions[k] = {
            "paired_clips": len(tv),
            "unscorable_clips": len(by_clip) - len(tv),
            "rater_votes": votes,
            "mean_total_variation": mean(tv) if len(tv) >= 2 else None,
            "mean_absolute_level_error": mean(delta) if len(delta) >= 2 else None,
        }
    return report | {
        "provider_evidence": "synthetic-fixture-only",
        "dimensions": dimensions,
        "acceptance": "not established: comparison to synthetic distributions only; no live Hume performance",
    }


def read_documents(paths: Sequence[Path]):
    if not 1 <= len(paths) <= MAX_RATERS:
        _fail("import-invalid")
    result = []
    try:
        for path in paths:
            with path.open("rb") as f:
                raw = f.read(LIMIT + 1)
            if len(raw) > LIMIT:
                _fail("import-invalid")
            result.append(raw)
    except OSError:
        raise ValueError("decision-rater-import-unavailable") from None
    return tuple(result)
