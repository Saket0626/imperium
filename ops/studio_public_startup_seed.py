"""Admit only a previously verified, public-only Studio startup cache.

The exact report and seed are ignored local lab assets. A different recipe,
missing or changed evidence, or failed copy leaves the original cold path.
The runtime independently checks binding and seed bytes again before restore.
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

from imperium.pilot.model_runtime import read_model_runtime
from imperium.pilot.model_startup_cache import MAX_SLOT_BYTES, SEED_FILE, cache_binding


CANDIDATE = (
    "studio-public-startup-cache-4096-20261202",
    "335cf61f5b24bbf4db5cf53f48f0d347f5d361b09017c2c7aceaa1859e7d8921",
)
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")


def stage_public_seed(config, private_root, stop, *, candidate=CANDIDATE):
    """Stage exactly one local public canary; return classification and owned path."""
    if stop.is_set():
        return {"state": "cancelled"}, None
    spec = read_model_runtime(config)
    if spec is None or spec.get("context_size") != 4096 or spec.get("threads") != 6 or "vulkan" not in spec:
        return {"state": "recipe-incompatible"}, None
    private_root = Path(private_root).resolve()
    root = private_root / candidate[0]
    report_path = root / "report.json"
    seed = root / "synthetic-slot" / "startup.bin"
    target = Path(config["state_directory"]).resolve() / SEED_FILE
    if (
        not target.is_relative_to(private_root)
        or not root.resolve().is_relative_to(private_root)
        or not seed.resolve().is_relative_to(root.resolve())
    ):
        return {"state": "path-rejected"}, None
    try:
        if not report_path.is_file() or not seed.is_file():
            return {"state": "absent"}, None
        if report_path.is_symlink() or seed.is_symlink() or report_path.stat().st_size > 65536:
            return {"state": "evidence-rejected"}, None
        raw = report_path.read_bytes()
        if sha256(raw).hexdigest() != candidate[1]:
            return {"state": "evidence-rejected"}, None
        report = json.loads(raw)
        metadata, slot = report["startup_cache"], report["slot"]
        trials = report["trials"]
        if (
            report.get("mode") != "prepare-cache"
            or report.get("verified_immutable_seed") is not True
            or report.get("live_provider_requests") != 0
            or report.get("spent_usd") != 0
            or type(trials) is not list
            or len(trials) != 2
            or [x.get("name") for x in trials] != ["cold", "restored-1"]
            or not all(x.get("port_closed") is True for x in trials)
            or not (trials[1].get("canary", {}).get("cached_tokens") or 0) > 0
            or set(metadata) != {"sha256", "binding"}
            or not all(type(v) is str and _DIGEST.fullmatch(v) for v in metadata.values())
            or type(slot.get("bytes")) is not int
            or not 0 < slot["bytes"] <= MAX_SLOT_BYTES
            or slot.get("sha256") != metadata["sha256"]
        ):
            return {"state": "evidence-rejected"}, None
        if metadata["binding"] != cache_binding(config, spec):
            return {"state": "recipe-incompatible"}, None
        if seed.stat().st_size != slot["bytes"] or target.exists():
            return {"state": "seed-rejected"}, None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {"state": "evidence-rejected"}, None

    # The new launch owns only this copy. The original sealed public seed is
    # never changed, and no live model slot or owner data is saved.
    temporary = target.with_suffix(".partial")
    created = False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with seed.open("rb") as source, temporary.open("xb") as out:
            created = True
            size = 0
            digest = sha256()
            while True:
                if stop.is_set():
                    return {"state": "cancelled"}, None
                block = source.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > slot["bytes"]:
                    return {"state": "seed-rejected"}, None
                digest.update(block)
                out.write(block)
        if size != slot["bytes"] or digest.hexdigest() != metadata["sha256"] or target.exists():
            return {"state": "seed-rejected"}, None
        temporary.rename(target)
        config["reasoning"]["local_runtime"]["startup_cache"] = metadata.copy()
        return {"state": "staged", "bytes": size, "binding": metadata["binding"]}, target
    except OSError:
        return {"state": "copy-failed"}, None
    finally:
        if created:
            temporary.unlink(missing_ok=True)
