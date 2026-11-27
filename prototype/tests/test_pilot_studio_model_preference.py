"""Preferred-warm launch choice: exact same recipe and no automatic fallback."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from imperium.pilot import studio_model_preference as prefer, studio_warm_model as warm
from imperium.pilot.supervision import RuntimeLock
from test_pilot_studio_warm_model import config_at


RECIPE = "2" * 64
INSTANCE = "1" * 32
NOW = 1000.0


def ready(**changes):
    return {
        "active": True,
        "fresh": True,
        "phase": "ready",
        "instance": INSTANCE,
        "recipe": RECIPE,
        "updated_at": NOW - 0.25,
        "expires_at": NOW + 3600,
        "last_released": None,
    } | changes


def unavailable(reason, *, active):
    return {"active": active, "fresh": False, "phase": "unavailable", "reason": reason}


class PreferredWarmChoiceTests(unittest.TestCase):
    def choose(self, observation, *, recipe=RECIPE, minutes=15, now=NOW):
        return prefer.select_preferred_model(observation, recipe, minutes, now=now)

    def test_only_exact_absent_host_permits_cold_and_matching_idle_host_reuses(self):
        self.assertEqual(self.choose(unavailable("host-inactive", active=False)), "cold")
        self.assertEqual(self.choose(ready()), "warm")
        self.assertEqual(self.choose(ready(last_released="3" * 32)), "warm")
        # A positive active lock with absent/stale descriptor never falls back
        # to cold, nor does an unverified lock miss count as genuine absence.
        for observation in (
            unavailable("host-lock-unavailable", active=False),
            unavailable("status-read-transient", active=True),
            unavailable("heartbeat-stale", active=True),
            unavailable("status-invalid", active=True),
            unavailable("host-inactive", active=False) | {"recipe": RECIPE},
            unavailable("host-inactive", active=True),
            ready(active=False),
            {"active": False, "fresh": False, "phase": "unavailable"},
        ):
            with self.subTest(observation=observation):
                with self.assertRaisesRegex(warm.WarmModelError, "host-unverified"):
                    self.choose(observation)

    def test_busy_loading_resetting_or_otherwise_unverified_host_never_cold(self):
        for phase in ("loading", "leased", "resetting"):
            with self.assertRaisesRegex(warm.WarmModelError, "host-busy"):
                self.choose(ready(phase=phase))
        for observation in (
            ready(phase="unavailable"),
            ready(phase=[]),
            ready(phase="unknown"),
            ready(updated_at=NOW - warm.STATUS_TTL),
            ready(updated_at=NOW + 0.01),
            ready(expires_at=NOW),
            ready(instance="wrong"),
            ready(recipe="wrong"),
            ready(last_released="wrong"),
            ready(port=1234),
            ready(fresh=False),
            ready(active=1),
            None,
        ):
            with self.subTest(observation=observation):
                with self.assertRaisesRegex(warm.WarmModelError, "host-unverified"):
                    self.choose(observation)

    def test_exact_recipe_and_lifetime_are_original_launch_contract(self):
        self.assertEqual(self.choose(ready(expires_at=NOW + 15 * 60 + warm.LEASE_SETUP_GRACE + 1)), "warm")
        for expiry in (NOW + 100, NOW + 15 * 60 + warm.LEASE_SETUP_GRACE):
            with self.assertRaisesRegex(warm.WarmModelError, "lifetime-insufficient"):
                self.choose(ready(expires_at=expiry))
        with self.assertRaisesRegex(warm.WarmModelError, "recipe-mismatch"):
            self.choose(ready(recipe="3" * 64))
        with TemporaryDirectory() as folder:
            path = Path(folder)
            original = config_at(path, 1234)
            exact = warm.recipe_fingerprint(original)
            self.assertEqual(warm.recipe_fingerprint(config_at(path, 9876)), exact)
            other = config_at(path, 1234)
            other["reasoning"]["local_runtime"]["context_size"] = 8192
            different = warm.recipe_fingerprint(other)
            self.assertNotEqual(exact, different)
            self.assertEqual(self.choose(ready(recipe=exact), recipe=exact), "warm")
            with self.assertRaisesRegex(warm.WarmModelError, "recipe-mismatch"):
                self.choose(ready(recipe=exact), recipe=different)
        for recipe, minutes, now in (
            ("", 15, NOW),
            (RECIPE, 31, NOW),
            (RECIPE, True, NOW),
            (RECIPE, 15, float("nan")),
        ):
            with self.assertRaisesRegex(warm.WarmModelError, "preference-invalid"):
                self.choose(ready(), recipe=recipe, minutes=minutes, now=now)

    def test_missing_warm_directory_never_created_by_selection(self):
        with TemporaryDirectory() as folder:
            missing = Path(folder) / "warm"
            self.assertEqual(prefer.observe_preferred_model(missing, RECIPE, 15), "cold")
            self.assertFalse(missing.exists())
            missing.mkdir()
            self.assertEqual(prefer.observe_preferred_model(missing, RECIPE, 15), "cold")
            self.assertEqual(list(missing.iterdir()), [])

    def test_unsafe_root_or_lock_is_not_treated_as_no_host(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "warm"
            root.write_text("fixture", encoding="utf-8")
            with patch.object(prefer, "warm_status") as observe:
                with self.assertRaisesRegex(warm.WarmModelError, "host-unverified"):
                    prefer.observe_preferred_model(root, RECIPE, 15)
                observe.assert_not_called()
            root.unlink()
            root.mkdir()
            (root / "supervisor.lock").mkdir()
            with patch.object(prefer, "warm_status") as observe:
                with self.assertRaisesRegex(warm.WarmModelError, "host-unverified"):
                    prefer.observe_preferred_model(root, RECIPE, 15)
                observe.assert_not_called()

    def test_actual_held_lock_ready_only_then_absent_with_same_old_status(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "warm"
            root.mkdir()
            lock = RuntimeLock(root / "supervisor.lock")
            self.assertTrue(lock.claim())
            try:
                now = time.time()
                data = {
                    key: value
                    for key, value in ready(updated_at=now, expires_at=now + 3600).items()
                    if key not in {"active", "fresh"}
                }
                path = root / "status.json"
                warm._write(path, data)
                raw = path.read_bytes()
                self.assertEqual(prefer.observe_preferred_model(root, RECIPE, 15), "warm")
                self.assertEqual(path.read_bytes(), raw)
                self.assertFalse((root / INSTANCE).exists())  # selection did not join
                warm._write(path, data | {"updated_at": now - 10})
                with self.assertRaisesRegex(warm.WarmModelError, "host-unverified"):
                    prefer.observe_preferred_model(root, RECIPE, 15)
                warm._write(path, data)
                self.assertEqual(json.loads(path.read_bytes()), data)
            finally:
                lock.close()
            # A previous ready descriptor without any held host lock is never
            # a reusable warm host, even if its timestamp remains fresh.
            self.assertEqual(prefer.observe_preferred_model(root, RECIPE, 15), "cold")
