"""Public-only startup seed admission without live inference or owner data."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

import run_shared_voice_studio as studio
from imperium.pilot.model_runtime import read_model_runtime
from imperium.pilot.model_startup_cache import SEED_FILE, cache_binding
from studio_public_startup_seed import stage_public_seed


class StudioPublicSeedTests(unittest.TestCase):
    def fixture(self, directory):
        root = Path(directory).resolve()
        config = studio.model_configuration(root / "each-run" / "model-state", 31337, 6, 4096, "vulkan")
        source = root / "verified" / "synthetic-slot"
        source.mkdir(parents=True)
        payload = b"public synthetic canary fixture"
        seed = source / "startup.bin"
        seed.write_bytes(payload)
        digest = sha256(payload).hexdigest()
        metadata = {"sha256": digest, "binding": cache_binding(config, read_model_runtime(config))}
        report = {
            "mode": "prepare-cache",
            "verified_immutable_seed": True,
            "live_provider_requests": 0,
            "spent_usd": 0,
            "trials": [
                {"name": "cold", "port_closed": True},
                {"name": "restored-1", "port_closed": True, "canary": {"cached_tokens": 10}},
            ],
            "slot": {"bytes": len(payload), "sha256": digest},
            "startup_cache": metadata,
        }
        raw = json.dumps(report).encode()
        (source.parent / "report.json").write_bytes(raw)
        return root, config, seed, payload, ("verified", sha256(raw).hexdigest())

    def test_exact_receipt_and_binding_stages_only_owned_copy(self):
        with TemporaryDirectory() as raw:
            root, config, seed, payload, pin = self.fixture(raw)
            report, staged = stage_public_seed(config, root, threading.Event(), candidate=pin)
            self.assertEqual(report["state"], "staged")
            self.assertEqual(staged.name, SEED_FILE)
            self.assertEqual(staged.read_bytes(), payload)
            self.assertEqual(seed.read_bytes(), payload)
            self.assertEqual(
                config["reasoning"]["local_runtime"]["startup_cache"]["sha256"], sha256(payload).hexdigest()
            )
            self.assertNotIn("google", config)

    def test_missing_tampered_and_incompatible_evidence_stays_cold(self):
        for kind in ("missing", "report-tampered", "recipe", "seed-tampered"):
            with self.subTest(kind=kind), TemporaryDirectory() as raw:
                root, config, seed, payload, pin = self.fixture(raw)
                if kind == "missing":
                    seed.unlink()
                elif kind == "report-tampered":
                    (seed.parent.parent / "report.json").write_text("{}")
                elif kind == "recipe":
                    config["reasoning"]["local_runtime"]["context_size"] = 8192
                else:
                    seed.write_bytes(b"x" * len(payload))
                report, staged = stage_public_seed(config, root, threading.Event(), candidate=pin)
                self.assertIsNone(staged)
                self.assertNotEqual(report["state"], "staged")
                self.assertNotIn("startup_cache", config["reasoning"]["local_runtime"])
                self.assertFalse((Path(config["state_directory"]) / SEED_FILE).exists())

    def test_cancel_and_existing_target_do_not_overwrite(self):
        with TemporaryDirectory() as raw:
            root, config, seed, payload, pin = self.fixture(raw)
            stop = threading.Event()
            stop.set()
            self.assertEqual(stage_public_seed(config, root, stop, candidate=pin)[0]["state"], "cancelled")
            stop.clear()
            target = Path(config["state_directory"]) / SEED_FILE
            target.parent.mkdir(parents=True)
            target.write_bytes(b"existing")
            self.assertEqual(
                stage_public_seed(config, root, stop, candidate=pin)[0]["state"], "seed-rejected"
            )
            self.assertEqual(target.read_bytes(), b"existing")

    def test_cancel_midcopy_removes_only_own_partial(self):
        class StopAfterAdmission:
            calls = 0

            def is_set(self):
                self.calls += 1
                return self.calls > 1

        with TemporaryDirectory() as raw:
            root, config, seed, payload, pin = self.fixture(raw)
            report, staged = stage_public_seed(config, root, StopAfterAdmission(), candidate=pin)
            self.assertEqual(report["state"], "cancelled")
            self.assertIsNone(staged)
            self.assertEqual(seed.read_bytes(), payload)
            self.assertEqual(list(Path(config["state_directory"]).iterdir()), [])
