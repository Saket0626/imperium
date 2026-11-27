"""Launcher boundary tests: no live provider credentials or requests."""

from contextlib import ExitStack, closing
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import run_shared_voice_studio as studio


class StudioLauncherTests(unittest.TestCase):
    def test_isolated_environment_rejects_provider_keys_and_proxy_routing(self):
        source = {
            "Path": "test-path",
            "SYSTEMROOT": "test-system",
            "GOOGLE_API_KEY": "private",
            "TWILIO_AUTH_TOKEN": "private",
            "HTTP_PROXY": "proxy",
            "PYTHONPATH": "bad-source",
            "VANCE_LOCAL_MODEL_KEY": "old-key",
            "LLAMA_API_KEY": "old-native",
            "HUME_API_KEY": "private",
        }
        env = studio.isolated_environment("owned-model-key", inherited=source)
        self.assertEqual(env[studio.KEY_ENV], "owned-model-key")
        self.assertEqual(env["Path"], "test-path")
        self.assertEqual(env["PYTHONPATH"], str(studio.SOURCE))
        self.assertEqual(env["HF_HUB_OFFLINE"], "1")
        self.assertTrue(set(source) & set(env) <= {"Path", "SYSTEMROOT", "PYTHONPATH", studio.KEY_ENV})
        pocket = studio.isolated_environment(inherited=source)
        self.assertNotIn(studio.KEY_ENV, pocket)

    def test_private_url_and_output_location(self):
        with TemporaryDirectory() as raw:
            directory = Path(raw)
            path = studio.private_file(directory / "link", base=directory)
            self.assertIsNone(studio.private_url(path, 12345))
            path.write_text("", encoding="utf-8")
            self.assertIsNone(studio.private_url(path, 12345))
            with self.assertRaises(studio.StudioError):
                studio.private_file(path, base=directory)
            key = "a" * 32
            path.write_text(f"http://127.0.0.1:12345/#{key}", encoding="utf-8")
            self.assertEqual(studio.private_url(path, 12345), f"http://127.0.0.1:12345/#{key}")
            for invalid in (
                f"http://localhost:12345/#{key}",
                f"http://127.0.0.1:9999/#{key}",
                "http://127.0.0.1:12345/#",
                "http://127.0.0.1:12345/?key=bad#" + key,
            ):
                path.write_text(invalid, encoding="utf-8")
                with self.assertRaises(studio.StudioError):
                    studio.private_url(path, 12345)
            with self.assertRaises(studio.StudioError):
                studio.private_file(directory / "../outside", base=directory)

    def test_default_local_profile_reuses_only_its_own_database(self):
        with TemporaryDirectory() as raw, ExitStack() as guards:
            root = Path(raw).resolve()
            run = root / "runs/temporary"
            args = studio.parser().parse_args([])
            with patch.object(studio, "STUDIO", root):
                initial = studio.profile_state(args, run, guards)
                self.assertEqual(initial, (root / "profiles/crew-studio", "crew-studio", False))
                sentinel = initial[0] / "profile.marker"
                sentinel.write_text("retained", encoding="ascii")
                self.assertEqual(studio.profile_state(args, run, guards), initial)
                self.assertEqual(sentinel.read_text(), "retained")
                fresh = studio.profile_state(studio.parser().parse_args(["--ephemeral"]), run, guards)
                self.assertEqual(fresh[0], run / "ephemeral-profile")
                with self.assertRaises(studio.StudioError):
                    studio.profile_state(studio.parser().parse_args(["--profile", "owner"]), run, guards)

    def test_owner_preview_requires_existing_verified_enabled_account_and_no_worker(self):
        from imperium.pilot.supervision import RuntimeLock

        with TemporaryDirectory() as raw:
            directory = Path(raw).resolve()
            state = directory / "state"
            state.mkdir()
            config = directory / "owner.json"
            config.write_text(json.dumps({"version": 1, "state_directory": "state"}), encoding="utf-8")
            database = state / "pilot.sqlite3"
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("CREATE TABLE accounts(id,sms_provider,enabled,provisioned)")
                db.execute("INSERT INTO accounts VALUES('owner','bandwidth',0,1)")
            args = studio.parser().parse_args(["--owner-config", str(config), "--owner-account", "owner"])
            before = database.read_bytes()
            with ExitStack() as guards, self.assertRaisesRegex(studio.StudioError, "not-enabled"):
                studio.profile_state(args, directory, guards)
            self.assertEqual(database.read_bytes(), before)
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("UPDATE accounts SET enabled=1")
            worker = RuntimeLock(state / "runtime/worker.lock")
            self.assertTrue(worker.acquire())
            try:
                with ExitStack() as guards, self.assertRaisesRegex(studio.StudioError, "worker-is-active"):
                    studio.profile_state(args, directory, guards)
            finally:
                worker.close()
            with ExitStack() as guards:
                self.assertEqual(studio.profile_state(args, directory, guards), (state, "owner", True))
                self.assertFalse(worker.acquire())
            self.assertTrue(worker.acquire())
            worker.close()
            with closing(sqlite3.connect(database)) as db, db:
                self.assertEqual(db.execute("SELECT enabled,provisioned FROM accounts").fetchone(), (1, 1))

    def test_model_config_contains_no_provider_or_secret(self):
        config = studio.model_configuration(Path("C:/private/model"), 12345, 6, 8192)
        self.assertEqual(set(config), {"version", "state_directory", "reasoning"})
        self.assertEqual(config["reasoning"]["endpoint"], "http://127.0.0.1:12345/v1/chat/completions")
        self.assertEqual(config["reasoning"]["api_key_env"], studio.KEY_ENV)

    def test_warm_mode_is_explicit_and_never_starts_overlapping_cold_model(self):
        cold = studio.parser().parse_args([])
        warm = studio.parser().parse_args(["--warm-model", "--context-size", "4096", "--device", "vulkan"])
        self.assertFalse(cold.warm_model)
        with patch("imperium.pilot.studio_warm_model.warm_host_active", return_value=False):
            studio.check_model_mode(cold)
            with self.assertRaisesRegex(studio.StudioError, "not-running"):
                studio.check_model_mode(warm)
        with patch("imperium.pilot.studio_warm_model.warm_host_active", return_value=True):
            studio.check_model_mode(warm)
            with self.assertRaisesRegex(studio.StudioError, "select-warm-or-stop"):
                studio.check_model_mode(cold)
        from imperium.pilot.studio_warm_model import recipe_fingerprint

        config = studio.model_configuration(Path("C:/private/model"), 22200, 6, 4096, "vulkan")
        stop = threading.Event()
        with patch("imperium.pilot.studio_warm_model.WarmLease") as lease:
            self.assertIs(
                studio.acquire_model_lease(warm, Path("C:/private/model"), stop), lease.return_value
            )
            lease.assert_called_once_with(
                studio.STUDIO / "warm-model", recipe_fingerprint(config), warm.minutes, stop=stop
            )

    def test_warm_launch_owns_only_voice_process_and_releases_instead_of_killing_model(self):
        with TemporaryDirectory() as raw, ExitStack() as patches:
            state = Path(raw).resolve()
            lease = Mock(port=23000, key="x" * 48, closed=False)
            lease.poll.side_effect = lambda: 1 if lease.closed else None

            def release():
                lease.closed = True
                return True

            lease.close.side_effect = release
            voice = Mock(returncode=0)
            voice.poll.return_value = 0
            patches.enter_context(patch.object(studio, "STUDIO", state / "studio"))
            patches.enter_context(patch.object(studio, "check_model_mode"))
            patches.enter_context(
                patch.object(studio, "profile_state", return_value=(state, "crew-test", False))
            )
            patches.enter_context(patch.object(studio, "owner_review_settings", return_value=({}, {})))
            patches.enter_context(patch.object(studio, "private_file", side_effect=lambda path: path))
            patches.enter_context(patch.object(studio, "acquire_model_lease", return_value=lease))
            ports = patches.enter_context(patch.object(studio, "ports", return_value=[23001, 23002]))
            patches.enter_context(patch.object(studio, "socket_closed", return_value=True))
            patches.enter_context(patch.object(studio, "private_url", return_value=None))
            patches.enter_context(
                patch.object(studio, "wait_until", side_effect=[True, True, "fixture-link"])
            )
            start = patches.enter_context(patch.object(studio, "start_process", return_value=voice))
            stopped = patches.enter_context(patch.object(studio, "stop_process"))
            life = patches.enter_context(patch("imperium.pilot.model_runtime.WindowsLifetime"))
            probe = patches.enter_context(patch("imperium.pilot.model_readiness.synthetic_probe"))
            args = studio.parser().parse_args(["--warm-model", "--ephemeral", "--no-expressive-speech"])
            report = {}
            studio.launch(args, threading.Event(), report)
            self.assertTrue(report["ready"])
            self.assertEqual(report["model_mode"], "warm-lease")
            self.assertTrue(report["warm_lease_reset_confirmed"])
            self.assertEqual(
                report["warm_lease_preflight"]["inference_probe"], "reused-same-owned-host-proof"
            )
            self.assertNotIn("model_probe", report)
            probe.assert_not_called()
            ports.assert_called_once_with(2)
            start.assert_called_once()
            self.assertIn("imperium.pilot.local_voice", start.call_args.args[0])
            self.assertNotIn("model-run", start.call_args.args[0])
            for call in stopped.call_args_list:
                self.assertIsNot(call.args[0], lease)
            lease.close.assert_called_once_with()
            life.return_value.close.assert_called_once_with()

    def test_offline_child_option_is_explicit_not_inferred_from_empty_config(self):
        preview = studio.parser().parse_args([])
        self.assertNotIn("--owner-offline", studio.voice_child_options(preview, True, None))
        self.assertNotIn("--owner-offline", studio.voice_child_options(preview, False, 23000))
        reviewed = studio.parser().parse_args(["--owner-local-review"])
        self.assertEqual(studio.voice_child_options(reviewed, True, None), ["--owner-local-review"])
        offline = studio.parser().parse_args(["--owner-local-review", "--owner-offline"])
        self.assertEqual(
            studio.voice_child_options(offline, True, None), ["--owner-local-review", "--owner-offline"]
        )

    def test_vulkan_is_explicit_pinned_and_cpu_default_is_unchanged(self):
        from imperium.pilot.model_runtime import read_model_runtime

        self.assertEqual(studio.parser().parse_args([]).device, "cpu")
        self.assertEqual(studio.parser().parse_args(["--device", "vulkan"]).device, "vulkan")
        cpu = studio.model_configuration(Path("C:/private/model"), 12345, 6, 4096)
        gpu = studio.model_configuration(Path("C:/private/model"), 12345, 6, 4096, "vulkan")
        self.assertEqual(cpu["reasoning"]["local_runtime"]["executable"], str(studio.LLAMA))
        self.assertNotIn("vulkan", cpu["reasoning"]["local_runtime"])
        spec = read_model_runtime(gpu)
        self.assertEqual(spec["executable"], str(studio.LLAMA_VULKAN))
        self.assertEqual(spec["model_file"], str(studio.QWEN))
        self.assertEqual(spec["model_sha256"], studio.QWEN_HASH)
        self.assertEqual(spec["executable_sha256"], studio.LLAMA_HASH)
        self.assertEqual(
            spec["vulkan"], {"device": "Vulkan0", "layers": 99, "backend_sha256": studio.VULKAN_BACKEND_HASH}
        )
        self.assertEqual(spec["context_size"], 4096)
        with self.assertRaisesRegex(studio.StudioError, "unsupported-local-studio-device"):
            studio.model_configuration(Path("C:/private/model"), 12345, 6, 4096, "other")

    def test_owner_review_requires_explicit_owner_and_filters_credentials(self):
        with TemporaryDirectory() as raw, ExitStack() as guards:
            directory = Path(raw).resolve()
            state = directory / "state"
            config = directory / "owner.json"
            env_name = "VANCE_GOOGLE_ENCRYPTION_KEY"
            source = {env_name: "protected-fixture", "HUME_API_KEY": "unrelated"}
            config.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "state_directory": "state",
                        "google": {"encryption_key_env": env_name, "other_field": "private"},
                        "bandwidth": {"other_field": "private"},
                    }
                ),
                encoding="utf-8",
            )
            crew = studio.parser().parse_args([])
            self.assertEqual(studio.owner_review_settings(crew, state, inherited=source), ({}, {}))
            invalid = studio.parser().parse_args(["--owner-local-review"])
            with self.assertRaisesRegex(studio.StudioError, "explicit-owner"):
                studio.profile_state(invalid, directory, guards)
            args = studio.parser().parse_args(
                [
                    "--owner-config",
                    str(config),
                    "--owner-account",
                    "owner",
                    "--owner-local-review",
                ]
            )
            settings, voice_environment = studio.owner_review_settings(args, state, inherited=source)
            self.assertEqual(settings, {"google": {"encryption_key_env": env_name}})
            self.assertEqual(voice_environment, {env_name: "protected-fixture"})
            self.assertNotIn(env_name, studio.isolated_environment(inherited=source))
            with self.assertRaisesRegex(studio.StudioError, "key-unavailable"):
                studio.owner_review_settings(args, state, inherited={})
            with self.assertRaisesRegex(studio.StudioError, "state-mismatch"):
                studio.owner_review_settings(args, directory, inherited=source)
            config.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "state_directory": "state",
                        "google": {"encryption_key_env": "HUME_API_KEY"},
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(studio.StudioError, "invalid-google-key-reference"):
                studio.owner_review_settings(args, state, inherited=source)

    def test_canvas_owner_review_key_is_independent_and_voice_only(self):
        with TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            config = root / "owner.json"
            state = root / "state"
            key = "VANCE_CANVAS_ENCRYPTION_KEY"
            profile = {"enabled": True, "operations": ["canvas.courses.list"], "encryption_key_env": key}
            config.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "state_directory": "state",
                        "canvas": profile,
                        "hume": {"api_key_env": "HUME_KEY"},
                    }
                ),
                encoding="utf-8",
            )
            args = studio.parser().parse_args(
                ["--owner-config", str(config), "--owner-account", "owner", "--owner-local-review"]
            )
            source = {
                key: "protected-canvas-fixture",
                "VANCE_GOOGLE_ENCRYPTION_KEY": "unrelated",
                "HUME_KEY": "unrelated",
            }
            settings, environment = studio.owner_review_settings(args, state, inherited=source)
            self.assertEqual(settings, {"canvas": profile})
            self.assertEqual(environment, {key: "protected-canvas-fixture"})
            self.assertNotIn(key, studio.isolated_environment(inherited=source))
            with self.assertRaisesRegex(studio.StudioError, "canvas-key-unavailable"):
                studio.owner_review_settings(args, state, inherited={})
            profile["encryption_key_env"] = "VANCE_GOOGLE_ENCRYPTION_KEY"
            config.write_text(
                json.dumps({"version": 1, "state_directory": "state", "canvas": profile}), encoding="utf-8"
            )
            with self.assertRaisesRegex(studio.StudioError, "invalid-canvas-key-reference"):
                studio.owner_review_settings(args, state, inherited=source)

    def test_github_owner_review_only_forwards_protected_key_and_exact_enabled_operations(self):
        with TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            config = root / "owner.json"
            state = root / "state"
            key = "VANCE_GITHUB_ENCRYPTION_KEY"
            profile = {
                "enabled": True,
                "operations": ["github.issue.get", "github.pull.get"],
                "encryption_key_env": key,
            }
            value = {"version": 1, "state_directory": "state", "github": profile | {"private_field": "omit"}}
            config.write_text(json.dumps(value), encoding="utf-8")
            args = studio.parser().parse_args(
                ["--owner-config", str(config), "--owner-account", "owner", "--owner-local-review"]
            )
            source = {
                key: "synthetic-protected-key",
                "GITHUB_TOKEN": "not-forwarded",
                "HUME_KEY": "not-forwarded",
            }
            self.assertEqual(
                studio.owner_review_settings(args, state, inherited=source),
                ({"github": profile}, {key: "synthetic-protected-key"}),
            )
            self.assertNotIn(key, studio.isolated_environment(inherited=source))
            with self.assertRaisesRegex(studio.StudioError, "github-key-unavailable"):
                studio.owner_review_settings(args, state, inherited={})
            value["github"]["encryption_key_env"] = "GITHUB_TOKEN"
            config.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaisesRegex(studio.StudioError, "invalid-github-key-reference"):
                studio.owner_review_settings(args, state, inherited=source)

    def test_new_independent_read_profiles_narrow_child_environment(self):
        with TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            config = root / "owner.json"
            state = root / "state"
            profiles = {
                "notion": {
                    "enabled": True,
                    "operations": ["notion.page.read"],
                    "encryption_key_env": "VANCE_NOTION_ENCRYPTION_KEY",
                },
                "microsoft_todo": {
                    "enabled": True,
                    "operations": ["microsoft.todo.tasks.list"],
                    "encryption_key_env": "VANCE_MICROSOFT_TODO_ENCRYPTION_KEY",
                },
            }
            config.write_text(
                json.dumps({"version": 1, "state_directory": "state", **profiles}), encoding="utf-8"
            )
            args = studio.parser().parse_args(
                ["--owner-config", str(config), "--owner-account", "owner", "--owner-local-review"]
            )
            keys = {profile["encryption_key_env"]: "synthetic-" + name for name, profile in profiles.items()}
            source = keys | {
                "NOTION_ACCESS_TOKEN": "not-forwarded",
                "MICROSOFT_REFRESH_TOKEN": "not-forwarded",
            }
            self.assertEqual(studio.owner_review_settings(args, state, inherited=source), (profiles, keys))
            for key in keys:
                self.assertNotIn(key, studio.isolated_environment(inherited=source))
            with self.assertRaisesRegex(studio.StudioError, "notion-key-unavailable"):
                studio.owner_review_settings(args, state, inherited={})
            offline = studio.parser().parse_args(
                [
                    "--owner-config",
                    str(config),
                    "--owner-account",
                    "owner",
                    "--owner-local-review",
                    "--owner-offline",
                ]
            )
            self.assertEqual(studio.owner_review_settings(offline, state, inherited={}), ({}, {}))
            profiles["notion"]["encryption_key_env"] = "NOTION_ACCESS_TOKEN"
            config.write_text(
                json.dumps({"version": 1, "state_directory": "state", **profiles}), encoding="utf-8"
            )
            with self.assertRaisesRegex(studio.StudioError, "invalid-notion-key-reference"):
                studio.owner_review_settings(args, state, inherited=source)

    def test_workspace_owner_review_forwards_only_enabled_profile_and_independent_key(self):
        with TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            config = root / "owner.json"
            state = root / "state"
            google_key = "VANCE_GOOGLE_ENCRYPTION_KEY"
            canvas_key = "VANCE_CANVAS_ENCRYPTION_KEY"
            for key in ("VANCE_WORKSPACE_ENCRYPTION_KEY", "VANCE_WORKSPACE_KEY"):
                profile = {
                    "enabled": True,
                    "operations": ["drive.search", "docs.read"],
                    "encryption_key_env": key,
                }
                config.write_text(
                    json.dumps(
                        {
                            "version": 1,
                            "state_directory": "state",
                            "google": {"encryption_key_env": google_key},
                            "canvas": {
                                "enabled": True,
                                "operations": ["canvas.courses.list"],
                                "encryption_key_env": canvas_key,
                            },
                            "google_workspace": profile | {"other_private_field": "omit"},
                            "hume": {"api_key_env": "HUME_KEY"},
                        }
                    ),
                    encoding="utf-8",
                )
                args = studio.parser().parse_args(
                    ["--owner-config", str(config), "--owner-account", "owner", "--owner-local-review"]
                )
                source = {
                    key: "workspace-fixture",
                    google_key: "google-fixture",
                    canvas_key: "canvas-fixture",
                    "HUME_KEY": "unrelated",
                }
                settings, environment = studio.owner_review_settings(args, state, inherited=source)
                self.assertEqual(settings["google_workspace"], profile)
                self.assertEqual(
                    environment,
                    {key: "workspace-fixture", google_key: "google-fixture", canvas_key: "canvas-fixture"},
                )
                self.assertNotIn(key, studio.isolated_environment(inherited=source))
                self.assertNotIn("HUME_KEY", environment)
                with self.assertRaisesRegex(studio.StudioError, "workspace-key-unavailable"):
                    studio.owner_review_settings(
                        args, state, inherited={google_key: "google", canvas_key: "canvas"}
                    )
                offline = studio.parser().parse_args(
                    [
                        "--owner-config",
                        str(config),
                        "--owner-account",
                        "owner",
                        "--owner-local-review",
                        "--owner-offline",
                    ]
                )
                self.assertEqual(studio.owner_review_settings(offline, state, inherited={}), ({}, {}))
            profile["encryption_key_env"] = "HUME_KEY"
            config.write_text(
                json.dumps({"version": 1, "state_directory": "state", "google_workspace": profile}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(studio.StudioError, "invalid-workspace-key-reference"):
                studio.owner_review_settings(args, state, inherited={"HUME_KEY": "not-an-encryption-key"})

    def test_final_asr_review_is_opt_in_and_only_changes_voice_child_path(self):
        base = studio.isolated_environment("owned-model-key", inherited={"Path": "fixture"})
        default = studio.parser().parse_args([])
        self.assertFalse(default.asr_final_review)
        self.assertEqual(studio.voice_child_environment(default, base, {}), base)
        selected = studio.parser().parse_args(["--asr-final-review"])
        with TemporaryDirectory() as raw:
            root = Path(raw)
            model = root / "whisper"
            deps = root / "deps"
            model.mkdir()
            deps.mkdir()
            with patch.multiple(studio, WHISPER_FINAL=model, SHERPA_REVIEW_DEPS=deps):
                voice = studio.voice_child_environment(selected, base, {"VANCE_WORKSPACE_KEY": "fixture"})
                self.assertEqual(voice["PYTHONPATH"], studio.os.pathsep.join((str(studio.SOURCE), str(deps))))
                self.assertEqual(voice["VANCE_WORKSPACE_KEY"], "fixture")
                self.assertEqual(base["PYTHONPATH"], str(studio.SOURCE))
                self.assertNotIn("VANCE_WORKSPACE_KEY", base)

    def test_reconnect_is_explicit_owner_setup_not_model_or_default_launch(self):
        with TemporaryDirectory() as raw, ExitStack() as guards:
            root = Path(raw).resolve()
            state = root / "state"
            config = root / "owner.json"
            config.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "state_directory": "state",
                        "google": {"encryption_key_env": "VANCE_GOOGLE_ENCRYPTION_KEY"},
                    }
                ),
                encoding="utf-8",
            )
            review = {"google": {"encryption_key_env": "VANCE_GOOGLE_ENCRYPTION_KEY"}}
            regular = studio.parser().parse_args(
                ["--owner-config", str(config), "--owner-account", "owner", "--owner-local-review"]
            )
            with patch(
                "imperium.pilot.studio_google_setup.reconnect_existing",
                return_value={"connected": True, "same_identity": True, "provider_read_verified": False},
            ) as consent:
                report = {}
                studio.prepare_owner_reconnect(regular, state, "owner", review, report)
                consent.assert_not_called()
                with self.assertRaisesRegex(studio.StudioError, "explicit-owner-review"):
                    studio.profile_state(studio.parser().parse_args(["--reconnect-google"]), root, guards)
                reconnect = studio.parser().parse_args(
                    [
                        "--owner-config",
                        str(config),
                        "--owner-account",
                        "owner",
                        "--owner-local-review",
                        "--reconnect-google",
                        "--open-browser",
                    ]
                )
                with self.assertRaisesRegex(studio.StudioError, "explicit-owner-review"):
                    studio.prepare_owner_reconnect(reconnect, state, "owner", {}, report)
                consent.assert_not_called()
                studio.prepare_owner_reconnect(reconnect, state, "owner", review, report)
                self.assertEqual(consent.call_args.args[2], "owner")
                self.assertTrue(report["google_reconnected"])
                self.assertFalse(report["google_provider_read_verified"])
                consent.return_value = {
                    "connected": True,
                    "same_identity": False,
                    "provider_read_verified": False,
                }
                with self.assertRaisesRegex(studio.StudioError, "reconnect-unverified"):
                    studio.prepare_owner_reconnect(reconnect, state, "owner", review, {})

    def test_offline_owner_mode_never_loads_configured_provider_keys(self):
        with TemporaryDirectory() as raw, ExitStack() as guards:
            root = Path(raw).resolve()
            config = root / "owner.json"
            state = root / "state"
            config.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "state_directory": "state",
                        "google": {"encryption_key_env": "VANCE_GOOGLE_ENCRYPTION_KEY"},
                    }
                ),
                encoding="utf-8",
            )
            args = studio.parser().parse_args(
                [
                    "--owner-config",
                    str(config),
                    "--owner-account",
                    "owner",
                    "--owner-local-review",
                    "--owner-offline",
                ]
            )
            self.assertEqual(studio.owner_review_settings(args, state, inherited={}), ({}, {}))
            with self.assertRaisesRegex(studio.StudioError, "owner-offline"):
                studio.profile_state(studio.parser().parse_args(["--owner-offline"]), root, guards)
            args.reconnect_google = True
            with self.assertRaisesRegex(studio.StudioError, "no-provider-reconnect"):
                studio.owner_review_settings(args, state, inherited={})

    def test_offline_pocket_config_and_pinned_assets(self):
        with TemporaryDirectory() as raw:
            directory = Path(raw)
            weights, tokenizer, voice, executable = (
                directory / n for n in ("weights", "tok", "voice", "exe")
            )
            for asset in (weights, tokenizer, voice, executable):
                asset.write_bytes(asset.name.encode())
            expected = {
                asset: hashlib.sha256(asset.read_bytes()).hexdigest()
                for asset in (weights, tokenizer, voice, executable)
            }
            config = directory / "offline.yaml"
            content = (
                f'weights_path: "{weights.as_posix()}"\n'
                f'weights_path_without_voice_cloning: "{weights.as_posix()}"\n'
                f'tokenizer_path: "{tokenizer.as_posix()}"\n'
            )
            config.write_text(content, encoding="utf-8")
            with patch.multiple(
                studio,
                POCKET_WEIGHTS=weights,
                POCKET_TOKENIZER=tokenizer,
                POCKET_CONFIG=config,
                POCKET_HASHES=expected,
            ):
                studio.validate_pocket(threading.Event())
                config.write_text(content + 'other_path: "https://example.test/download"\n', encoding="utf-8")
                with self.assertRaisesRegex(studio.StudioError, "not-offline"):
                    studio.validate_pocket(threading.Event())
                config.write_text(content, encoding="utf-8")
                voice.write_bytes(b"changed")
                with self.assertRaisesRegex(studio.StudioError, "hash-mismatch"):
                    studio.validate_pocket(threading.Event())

    def test_port_selection_and_stop_cancellation(self):
        selected = studio.ports()
        self.assertEqual(len(set(selected)), 3)
        self.assertTrue(all(studio.socket_closed(port) for port in selected))
        stop, canceled = threading.Event(), threading.Event()
        cancellation = SimpleNamespace(cancel=canceled.set)
        child = SimpleNamespace(poll=lambda: None)

        def probe(*_):
            stop.set()
            return canceled.wait(2)

        self.assertTrue(studio.probe_with_stop(probe, {}, "private", stop, child, cancellation))


if __name__ == "__main__":
    unittest.main()
