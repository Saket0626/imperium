"""Warm Telegram launcher against a disposable model HTTP peer and fake worker."""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import run_telegram_owner as launcher

from imperium.pilot.store import Store
from imperium.pilot.studio_warm_model import recipe_fingerprint, WarmModelError
from imperium.pilot.supervision import RuntimeLock

TOKEN = "123456789:synthetic-telegram-bot-token-value"
MODEL_KEY = "m" * 48
GOOGLE = "VANCE_GOOGLE_TELEGRAM_FIXTURE_ENCRYPTION_KEY"
TODO = "VANCE_MICROSOFT_TODO_TELEGRAM_FIXTURE_ENCRYPTION_KEY"
KEYS = {
    name: base64.urlsafe_b64encode(bytes([i] * 32)).decode()
    for i, name in enumerate((launcher.GRANT_ENV, GOOGLE, TODO), 10)
}


class LocalModel:
    def __init__(self):
        self.calls = []
        self.valid = True
        self.idle = True
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                outer.calls.append(self.path)
                if self.headers.get("Authorization") != "Bearer " + MODEL_KEY or not outer.valid:
                    self.send_error(401)
                    return
                rows = {
                    "/health": {"status": "ok"},
                    "/v1/models": {"data": [{"id": "vance-local"}]},
                    "/slots": [{"is_processing": not outer.idle}],
                }
                if self.path not in rows:
                    self.send_error(404)
                    return
                raw = json.dumps(rows[self.path]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class FakeLease:
    def __init__(self, case):
        self.case = case
        self.port = case.model.server.server_port
        self.key = MODEL_KEY
        self.closed = False
        self.stale = False

    def poll(self):
        return 1 if self.stale or self.closed else None

    def close(self):
        self.closed = True
        self.case.events.append("release")
        self.key = None
        return self.case.reset


class FakeWorker:
    def __init__(self, result=0, alive=False):
        self.result = result
        self.alive = alive

    def poll(self):
        return None if self.alive else self.result


class TelegramLauncherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.state = self.base / "state"
        self.store = Store(self.state / "pilot.sqlite3")
        self.store.register("owner", "+15555550101", "+15555550202", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.path = self.base / "owner.json"
        self.config = {
            "version": 1,
            "state_directory": str(self.state),
            "google": {"encryption_key_env": GOOGLE, "client_secrets_file": "fake-secret-file"},
            "microsoft_todo": {
                "enabled": True,
                "operations": ["microsoft.todo.tasks.list"],
                "encryption_key_env": TODO,
            },
            "reasoning": {"endpoint": "https://example.test/forbidden", "api_key_env": "FORBIDDEN_MODEL"},
            "public_base_url": "https://example.test/forbidden",
            "twilio": {"owner": {"auth_token_env": "FORBIDDEN_CARRIER"}},
        }
        self.save_config()
        self.model = LocalModel()
        self.addCleanup(self.model.close)
        self.events = []
        self.lease = None
        self.reset = True
        self.worker = FakeWorker()
        self.args = SimpleNamespace(
            config=self.path, account="owner", minutes=1, threads=6, context_size=4096, device="cpu"
        )
        self.inherited = KEYS | {
            launcher.TOKEN_ENV: TOKEN,
            "FORBIDDEN_CARRIER": "synthetic-carrier",
            "FORBIDDEN_MODEL": "synthetic-remote-model",
            "VANCE_LOCAL_MODEL_KEY": "ambient-wrong-model",
            "HTTPS_PROXY": "https://example.test/forbidden",
            "SYSTEMROOT": "fixture-windows",
        }

    def save_config(self):
        self.path.write_text(json.dumps(self.config), encoding="utf-8")

    def make_lease(self, root, recipe, minutes, *, stop):
        self.assertEqual(root, self.base / "warm")
        self.assertEqual(
            recipe,
            recipe_fingerprint(
                launcher.studio.model_configuration(
                    self.state, 1, self.args.threads, self.args.context_size, self.args.device
                )
            ),
        )
        self.assertEqual(minutes, min(30, self.args.minutes + 1))
        self.events.append("lease")
        self.lease = FakeLease(self)
        return self.lease

    def spawn(self, command, environment):
        self.events.append("spawn")
        lock = RuntimeLock(self.state / "runtime/worker.lock")
        self.assertTrue(lock.claim(), "The actual worker child must own the account worker lock")
        lock.close()
        self.assertEqual(command[1:3], ["-m", "imperium.pilot.telegram_setup"])
        path = Path(command[command.index("--config") + 1])
        self.assertTrue(path.is_file())
        self.assertEqual(
            command[command.index("--account") + 1 :], ["owner", "run", "--minutes", str(self.args.minutes)]
        )
        config = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(set(config), {"version", "state_directory", "reasoning", "google", "microsoft_todo"})
        self.assertEqual(config["state_directory"], str(self.state))
        self.assertEqual(
            config["reasoning"],
            launcher.studio.model_configuration(
                self.state,
                self.model.server.server_port,
                self.args.threads,
                self.args.context_size,
                self.args.device,
            )["reasoning"],
        )
        self.assertEqual(config["google"], {"encryption_key_env": GOOGLE})
        self.assertEqual(config["microsoft_todo"], self.config["microsoft_todo"])
        for token in [TOKEN, MODEL_KEY, *KEYS.values()]:
            self.assertNotIn(token, json.dumps(config))
            self.assertNotIn(token, json.dumps(command))
        self.assertEqual(
            {k: v for k, v in environment.items() if k.startswith("VANCE_")},
            KEYS | {launcher.TOKEN_ENV: TOKEN, "VANCE_LOCAL_MODEL_KEY": MODEL_KEY},
        )
        for name in ("FORBIDDEN_CARRIER", "FORBIDDEN_MODEL", "HTTPS_PROXY"):
            self.assertNotIn(name, environment)
        return self.worker

    def lifetime(self):
        self.events.append("job")
        return SimpleNamespace(close=lambda: self.events.append("job-close"))

    def stop_child(self, child):
        self.assertIs(child, self.worker)
        self.assertFalse(self.lease.closed)
        self.events.append("reap")
        child.alive = False

    def launch(self, **changes):
        args = {
            "inherited": self.inherited,
            "warm_root": self.base / "warm",
            "temp_root": self.base / "runs",
            "lease_factory": self.make_lease,
            "spawn": self.spawn,
            "lifetime_factory": self.lifetime,
            "stop_child": self.stop_child,
        } | changes
        result = launcher.launch(self.args, **args)
        return result

    def test_actual_authenticated_health_idle_and_exact_private_overlay_cleanup(self):
        self.assertEqual(self.launch(), 0)
        self.assertEqual(self.model.calls, ["/health", "/v1/models", "/slots"])
        self.assertEqual(self.events, ["lease", "job", "spawn", "reap", "job-close", "release"])
        self.assertEqual(list((self.base / "runs").iterdir()), [])
        self.assertTrue(self.lease.closed)
        self.assertIsNone(self.lease.key)

    def test_missing_launch_token_peer_key_or_warm_host_refuses_before_spawn(self):
        for name in (launcher.TOKEN_ENV, TODO):
            with self.subTest(name=name):
                without = {k: v for k, v in self.inherited.items() if k != name}
                with self.assertRaises(Exception):
                    self.launch(inherited=without)
                self.assertEqual(self.events, [])

        def missing(*args, **kwargs):
            raise WarmModelError("warm-model-not-ready")

        with self.assertRaises(WarmModelError):
            self.launch(lease_factory=missing)
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.events, [])

    def test_health_or_busy_slot_refusal_releases_without_child(self):
        def immediate(check, children, stop, seconds, error):
            if not check():
                raise launcher.studio.StudioError(error)

        with patch.object(launcher.studio, "wait_until", side_effect=immediate):
            self.model.valid = False
            with self.assertRaises(Exception):
                self.launch()
            self.assertEqual(self.events, ["lease", "release"])
            self.assertEqual(self.model.calls, ["/health"])
            self.events.clear()
            self.model.calls.clear()
            self.model.valid = True
            self.model.idle = False
            with self.assertRaises(Exception):
                self.launch()
            self.assertEqual(self.events, ["lease", "release"])
            self.assertEqual(self.model.calls, ["/health", "/v1/models", "/slots"])

    def test_stale_lease_stops_child_then_releases_no_success_claim(self):
        self.worker.alive = True

        def spawn(*args):
            answer = self.spawn(*args)
            self.lease.stale = True
            return answer

        with self.assertRaisesRegex(launcher.TelegramLaunchError, "runtime-interrupted"):
            self.launch(spawn=spawn)
        self.assertEqual(self.events, ["lease", "job", "spawn", "reap", "job-close", "release"])
        self.assertFalse(self.worker.alive)
        self.assertEqual(list((self.base / "runs").iterdir()), [])

    def test_unconfirmed_reset_is_not_a_successful_runtime(self):
        self.reset = False
        with self.assertRaisesRegex(launcher.TelegramLaunchError, "release-unverified"):
            self.launch()
        self.assertEqual(self.events[-3:], ["reap", "job-close", "release"])

    def test_explicit_new_key_preflight_refuses_existing_grant_and_worker(self):
        launcher.new_key_preflight(self.path, "owner")
        lock = RuntimeLock(self.state / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            with self.assertRaisesRegex(launcher.TelegramLaunchError, "existing-worker-active"):
                launcher.new_key_preflight(self.path, "owner")
        finally:
            lock.close()
        with self.store.db() as db:
            db.execute("CREATE TABLE telegram_grants(account_id TEXT PRIMARY KEY)")
            db.execute("INSERT INTO telegram_grants VALUES('owner')")
        with self.assertRaisesRegex(launcher.TelegramLaunchError, "existing-grant-state"):
            launcher.new_key_preflight(self.path, "owner")

    def test_projection_changed_during_health_refused_before_worker(self):
        def changed(config, *, environment):
            self.config["microsoft_todo"]["operations"] = ["microsoft.todo.lists.list"]
            self.save_config()
            return launcher.model_slot_idle(config, environment=environment)

        with self.assertRaisesRegex(launcher.TelegramLaunchError, "provider-configuration-changed"):
            self.launch(idle=changed)
        self.assertEqual(self.events, ["lease", "release"])

    def test_child_creation_failure_closes_job_and_releases_warm_lease(self):
        def refused(*args):
            raise OSError("fixture child cannot start")

        with self.assertRaises(OSError):
            self.launch(spawn=refused)
        self.assertEqual(self.events, ["lease", "job", "job-close", "release"])
        self.assertEqual(list((self.base / "runs").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
