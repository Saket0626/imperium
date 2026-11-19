"""Supervisor coordination checks with simulated child handles; no model/provider calls."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from imperium.pilot.supervision import supervise


class ModelSupervisionTests(unittest.TestCase):
    def exercise(self, model_health_values, inference_values=None):
        temporary = tempfile.TemporaryDirectory(prefix="vance model coordination ")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        config = root / "pilot.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": "state",
                    "reasoning": {"api_key_env": "VANCE_LOCAL_MODEL_KEY", "local_runtime": {}},
                }
            ),
            encoding="utf-8",
        )
        snapshots, launched, health_keys, shutdown = [], [], [], []
        statuses = iter(model_health_values)
        inference_states = iter(inference_values or model_health_values)

        class Inference:
            def __init__(self, probe, *, slot_idle):
                if not callable(slot_idle):
                    raise AssertionError("managed readiness requires a slot check")

            def tick(self, identity, healthy):
                ready = healthy and next(inference_states)
                return {
                    "ready": ready,
                    "state": "inference-verified" if ready else "checking-inference",
                    "attempts": 1,
                }

            def proof(self, instance, key, snapshot):
                return dict(snapshot, instance=instance)

            def close(self):
                pass

        class Stop:
            stopped = False

            def is_set(self):
                return self.stopped

            def wait(self, seconds):
                if len(health_keys) >= len(model_health_values):
                    self.stopped = True

        stop = Stop()

        @contextmanager
        def stop_context():
            yield stop

        class Pipe:
            closed = False

            def close(self):
                self.closed = True
                shutdown.append(("close", self.role))

        class Process:
            def __init__(self, args, **kwargs):
                self.pid = 7000 + len(launched)
                self.args, self.environment = args, kwargs["env"]
                self.stdin, self.returncode = Pipe(), None
                self.stdin.role = next(name for name in ("serve", "worker", "model-run") if name in args)
                launched.append(self)

            def poll(self):
                return self.returncode

            def wait(self, timeout):
                shutdown.append(("wait", self.stdin.role))
                self.returncode = 0
                return 0

        def probe(config, *, environment):
            health_keys.append(environment["VANCE_LOCAL_MODEL_KEY"])
            ready = next(statuses)
            return {"configured": True, "ready": ready, "state": "ready" if ready else "health-unavailable"}

        def publish(path, value):
            snapshots.append(json.loads(json.dumps(value)))

        web_health = {"web": True, "worker_heartbeat_recent": True, "worker_last_seen": 10**12}
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("imperium.pilot.model_runtime.read_model_runtime", return_value={"configured": True}),
            patch("imperium.pilot.model_runtime.model_health", side_effect=probe),
            patch("imperium.pilot.model_readiness.InferenceReadiness", Inference),
            patch("imperium.pilot.supervision.stop_event", side_effect=stop_context),
            patch("imperium.pilot.supervision.subprocess.Popen", side_effect=Process),
            patch("imperium.pilot.supervision._health", side_effect=lambda *_: dict(web_health)),
            patch("imperium.pilot.supervision._write", side_effect=publish),
        ):
            self.assertEqual(supervise(config), 0)
            self.assertNotIn("VANCE_LOCAL_MODEL_KEY", os.environ)
        self.assertLess(shutdown.index(("wait", "worker")), shutdown.index(("close", "model-run")))
        self.assertLess(shutdown.index(("wait", "serve")), shutdown.index(("close", "model-run")))
        return snapshots, launched, health_keys

    def test_model_readiness_gates_full_stack_and_recovers(self):
        snapshots, launched, keys = self.exercise([False, True, True, False, True], [False, False, True])
        live = [
            item
            for item in snapshots
            if "health" in item and item["state"] in ("running", "degraded", "starting")
        ]
        self.assertEqual([item["ready"] for item in live], [False, False, False, False, True])
        self.assertEqual(
            [item["health"]["model_transport"] for item in live], [False, True, True, False, True]
        )
        self.assertEqual(
            [item["health"]["model_transport_state"] for item in live],
            ["health-unavailable", "ready", "ready", "health-unavailable", "ready"],
        )
        self.assertEqual(snapshots[-1]["health"]["model_transport_state"], "stopped")
        self.assertTrue(all(item["children"]["worker"]["running"] for item in live))
        self.assertEqual({"model", "web", "worker"}, set(live[-1]["children"]))
        self.assertTrue(all(process.stdin.closed for process in launched))
        self.assertTrue(all(process.returncode == 0 for process in launched))

    def test_run_key_is_shared_only_in_child_environments_and_rotates(self):
        snapshots, launched, keys = self.exercise([True])
        key = keys[0]
        self.assertGreaterEqual(len(key), 32)
        self.assertTrue(all(process.environment["VANCE_LOCAL_MODEL_KEY"] == key for process in launched))
        self.assertTrue(all(key not in argument for process in launched for argument in process.args))
        self.assertNotIn(key, json.dumps(snapshots))
        _, _, next_keys = self.exercise([True])
        self.assertNotEqual(key, next_keys[0])


if __name__ == "__main__":
    unittest.main()
