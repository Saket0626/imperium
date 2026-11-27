"""Opt-in launch choice for a currently owned warm model; no launch authority.

Call the observer under the existing Studio/warm-host startup exclusion lock.
The ordinary cold/explicit warm launch contracts remain separate. This helper
neither joins a lease nor starts or stops any service, model or provider.
"""

from pathlib import Path
import stat
import time
from typing import Literal

from .studio_warm_model import (
    LEASE_SETUP_GRACE,
    MAX_LEASE_MINUTES,
    STATUS_TTL,
    WarmModelError,
    _is_id,
    _is_recipe,
    _is_time,
    warm_status,
)


_ABSENT = {"active": False, "fresh": False, "phase": "unavailable", "reason": "host-inactive"}
_READY_FIELDS = {
    "active",
    "fresh",
    "phase",
    "instance",
    "recipe",
    "updated_at",
    "expires_at",
    "last_released",
}


def select_preferred_model(status, recipe, minutes, *, now) -> Literal["cold", "warm"]:
    """Choose once from an actual status observation, never a stale fallback.

    A genuinely absent host permits the ordinary cold path. Any active but
    unverified, non-idle, mismatched or too-short host is an explicit failure;
    it must not cause an overlapping cold launch. Reusing a host still requires
    the usual exact WarmLease acquisition and authenticated idle preflight.
    """
    if (
        not _is_recipe(recipe)
        or type(minutes) is not int
        or not 1 <= minutes <= MAX_LEASE_MINUTES
        or not _is_time(now)
    ):
        raise WarmModelError("warm-model-preference-invalid")
    if (
        type(status) is not dict
        or type(status.get("active")) is not bool
        or type(status.get("fresh")) is not bool
    ):
        raise WarmModelError("warm-model-preference-host-unverified")
    if status == _ABSENT:
        return "cold"
    if status["active"] is not True or status["fresh"] is not True:
        raise WarmModelError("warm-model-preference-host-unverified")
    phase = status.get("phase")
    if phase in ("loading", "leased", "resetting"):
        raise WarmModelError("warm-model-preference-host-busy")
    if (
        phase != "ready"
        or set(status) != _READY_FIELDS
        or not _is_id(status.get("instance"))
        or not _is_recipe(status.get("recipe"))
        or status.get("last_released") is not None
        and not _is_id(status["last_released"])
        or not _is_time(status.get("updated_at"))
        or not _is_time(status.get("expires_at"))
        or not 0 <= now - status["updated_at"] < STATUS_TTL
        or status["expires_at"] <= now
    ):
        raise WarmModelError("warm-model-preference-host-unverified")
    if status["recipe"] != recipe:
        raise WarmModelError("warm-model-recipe-mismatch")
    if status["expires_at"] <= now + minutes * 60 + LEASE_SETUP_GRACE:
        raise WarmModelError("warm-model-lifetime-insufficient")
    return "warm"


def _check_path(path, predicate):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        raise WarmModelError("warm-model-preference-host-unverified") from None
    if not predicate(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise WarmModelError("warm-model-preference-host-unverified")
    return True


def observe_preferred_model(root, recipe, minutes) -> Literal["cold", "warm"]:
    """Read current local status only, under the caller's existing launch lock.

    Missing state is distinguishable from unsafe/reparse/non-file state. The
    owner configuration, credentials, provider and native model are untouched.
    The caller must not cold-retry a failed warm acquisition or automatically
    start a host; the ordinary launcher fences remain the final authority.
    """
    root = Path(root)
    if not _check_path(root, stat.S_ISDIR) or not _check_path(root / "supervisor.lock", stat.S_ISREG):
        # Warm-host startup shares the caller's exclusion lock; while that is
        # held, no missing descriptor/lock is manufactured by this decision.
        return select_preferred_model(dict(_ABSENT), recipe, minutes, now=time.time())
    observation = warm_status(root)
    # Capture wall time after the read; a concurrent newer atomic descriptor
    # must not incorrectly look future-dated due to taking now before reading.
    return select_preferred_model(observation, recipe, minutes, now=time.time())
