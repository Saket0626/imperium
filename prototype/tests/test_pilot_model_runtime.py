"""Local runtime validation, HTTP identity and actual Windows descendant ownership."""

from contextlib import nullcontext
import hashlib
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from imperium.pilot.model_runtime import (
    DEFAULT_BATCH_SIZE,
    _environment,
    _launch_native,
    _verify_file,
    model_health,
    model_slot_idle,
    read_model_runtime,
    run_model,
)
from imperium.pilot.model_startup_cache import cache_binding, SEED_FILE, SLOT_FILE, stage_seed

VULKAN = {"device": "Vulkan0", "layers": 99, "backend_sha256": "c" * 64}


def configuration(port=8089):
    return {
        "reasoning": {
            "endpoint": f"http://127.0.0.1:{port}/v1/chat/completions",
            "model": "vance-local",
            "api_key_env": "VANCE_LOCAL_MODEL_KEY",
            "local_runtime": {
                "executable": str(Path(sys.executable).resolve()),
                "model_file": str(Path(__file__).resolve()),
                "executable_sha256": "a" * 64,
                "model_sha256": "b" * 64,
            },
        }
    }


class ModelRuntimeTests(unittest.TestCase):
    def test_restart_lab_matches_the_configured_seed_binding_with_isolated_state(self):
        ops = str(Path(__file__).resolve().parents[2] / "ops")
        with patch.object(sys, "path", [ops, *sys.path]):
            from benchmark_model_restart import fixture_runtime

        config = configuration()
        config.update(
            version=1,
            google={"encryption_key_env": "PRIVATE_ENV_NAME", "private_fixture": "never-copy"},
            bandwidth={"owner": {"private_fixture": "never-copy"}},
            public_base_url="https://must-not-be-copied.test",
        )
        config["reasoning"].update(system_message_mode="first-only", local_thinking=False, max_tokens=256)
        config["reasoning"]["local_runtime"]["batch_size"] = 128
        config["reasoning"]["local_runtime"]["vulkan"] = VULKAN
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "source.json"
            config["state_directory"] = temp
            runtime = config["reasoning"]["local_runtime"]
            runtime["startup_cache"] = {"sha256": "a" * 64, "binding": "b" * 64}
            path.write_text(json.dumps(config), encoding="utf-8")
            selected = fixture_runtime(path)

        self.assertEqual(set(selected), {"reasoning", "google"})
        self.assertNotIn("never-copy", json.dumps(selected))
        self.assertNotIn("PRIVATE_ENV_NAME", json.dumps(selected))
        self.assertNotIn("startup_cache", selected["reasoning"]["local_runtime"])
        self.assertNotIn("endpoint", selected["reasoning"])
        self.assertEqual(selected["reasoning"]["max_tokens"], 256)
        self.assertEqual(selected["reasoning"]["local_runtime"]["vulkan"], VULKAN)
        selected["reasoning"]["endpoint"] = "http://127.0.0.1:5000/v1/chat/completions"
        self.assertEqual(
            cache_binding(selected, read_model_runtime(selected)),
            cache_binding(config, read_model_runtime(config)),
        )

    def test_cache_preparation_preserves_the_local_only_catalog(self):
        ops = str(Path(__file__).resolve().parents[2] / "ops")
        with patch.object(sys, "path", [ops, *sys.path]):
            from benchmark_model_restart import fixture_runtime

        config = configuration()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "source.json"
            config.update(version=1, state_directory=root, public_base_url="https://must-not-be-copied.test")
            path.write_text(json.dumps(config), encoding="utf-8")
            selected = fixture_runtime(path, calendar_followup=False)
            with self.assertRaisesRegex(ValueError, "requires the same configured tool catalog"):
                fixture_runtime(path)
        self.assertNotIn("google", selected)
        self.assertNotIn("must-not-be-copied", json.dumps(selected))
        selected["reasoning"]["endpoint"] = config["reasoning"]["endpoint"]
        self.assertEqual(
            cache_binding(selected, read_model_runtime(selected)),
            cache_binding(config, read_model_runtime(config)),
        )

    def test_cache_preparation_requires_reuse_without_running_a_calendar_fixture(self):
        ops = str(Path(__file__).resolve().parents[2] / "ops")
        with patch.object(sys, "path", [ops, *sys.path]):
            import benchmark_model_restart as benchmark

        for cached_tokens in (0, 12):
            with self.subTest(cached_tokens=cached_tokens), tempfile.TemporaryDirectory() as temp:
                output = Path(temp)
                slot = output / "synthetic-slot"
                slot.mkdir()
                (slot / SLOT_FILE).write_bytes(b"public fixture seed")
                start = nullcontext((configuration(), 8089, "fixture", 0))
                report = {"trials": [], "slot": {"tokens": 12}}
                with (
                    patch.object(benchmark, "owned_model", return_value=start),
                    patch.object(benchmark, "model_slot_idle", return_value=True),
                    patch.object(benchmark, "synthetic_probe", return_value={"cached_tokens": cached_tokens}),
                    patch.object(
                        benchmark,
                        "slot_request",
                        side_effect=[(401, {}), (200, {"n_restored": 12}), (500, {}), (500, {})],
                    ),
                    patch.object(benchmark, "fixture_calendar_followup") as followup,
                ):
                    if cached_tokens:
                        benchmark.trial(output, report, "restore", restore=True, calendar_followup=False)
                    else:
                        with self.assertRaisesRegex(RuntimeError, "did not reuse the restored prompt"):
                            benchmark.trial(output, report, "restore", restore=True, calendar_followup=False)
                    followup.assert_not_called()
                record = json.loads((output / "report.json").read_text(encoding="utf-8"))
                self.assertEqual("failure" in record["trials"][0], not cached_tokens)
                self.assertNotIn("followup", record["trials"][0])

    def test_restart_calendar_followup_delivers_the_date_question_before_answering(self):
        ops = str(Path(__file__).resolve().parents[2] / "ops")
        with patch.object(sys, "path", [ops, *sys.path]):
            import benchmark_model_restart as benchmark

        with patch.object(benchmark, "ChatReasoner") as reasoner:
            reasoner.return_value.respond.side_effect = AssertionError("The exact date needs no model call")
            report = benchmark.fixture_calendar_followup(configuration(), "fixture-key")
        self.assertEqual(report["date_clarification_delivery"], "reconciled")
        self.assertEqual(report["calls"], [])
        self.assertEqual(report["calendar_writes"], 1)

    def test_startup_seed_staging_requires_expected_bytes_and_public_catalog(self):
        config = configuration()
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as state, tempfile.TemporaryDirectory() as stage:
            config["state_directory"] = state
            slot = Path(state) / SEED_FILE
            staging = Path(stage)
            public_seed = b"synthetic seed fixture"
            local_runtime = config["reasoning"]["local_runtime"]
            local_runtime["startup_cache"] = {
                "sha256": hashlib.sha256(public_seed).hexdigest(),
                "binding": cache_binding(config, read_model_runtime(config)),
            }
            spec = read_model_runtime(config)
            self.assertEqual(stage_seed(config, spec, staging, stop), ("absent", 0))
            slot.write_bytes(public_seed)
            config["google"] = {"encryption_key_env": "different-public-tool-set"}
            self.assertEqual(stage_seed(config, spec, staging, stop), ("incompatible", 0))
            self.assertFalse((staging / SLOT_FILE).exists())
            del config["google"]
            local_runtime["batch_size"] = 128
            self.assertEqual(
                stage_seed(config, read_model_runtime(config), staging, stop), ("incompatible", 0)
            )
            self.assertFalse((staging / SLOT_FILE).exists())
            del local_runtime["batch_size"]
            slot.write_bytes(b"different fixture bytes")
            self.assertEqual(stage_seed(config, spec, staging, stop), ("rejected", 0))
            (staging / SLOT_FILE).unlink()
            slot.write_bytes(public_seed)
            self.assertEqual(stage_seed(config, spec, staging, stop), ("staged", len(public_seed)))
            self.assertEqual((staging / SLOT_FILE).read_bytes(), public_seed)

    def test_optional_batch_size_binds_native_launch_and_cache(self):
        config = configuration()
        runtime = config["reasoning"]["local_runtime"]
        default = read_model_runtime(config)
        default_binding = cache_binding(config, default)
        with (
            patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True),
            patch("imperium.pilot.model_runtime.subprocess.Popen") as launch,
        ):
            _launch_native(default, 8089, {})
            self.assertNotIn("--batch-size", launch.call_args.args[0])
            runtime["batch_size"] = DEFAULT_BATCH_SIZE
            self.assertEqual(cache_binding(config, read_model_runtime(config)), default_binding)
            runtime["batch_size"] = 128
            smaller = read_model_runtime(config)
            self.assertNotEqual(cache_binding(config, smaller), default_binding)
            _launch_native(smaller, 8089, {})
            self.assertEqual(launch.call_args.args[0][-2:], ["--batch-size", "128"])

    def test_explicit_vulkan_device_binds_native_launch_and_startup_cache(self):
        config = configuration()
        runtime = config["reasoning"]["local_runtime"]
        default = read_model_runtime(config)
        cpu_binding = cache_binding(config, default)
        runtime["vulkan"] = VULKAN
        accelerator = read_model_runtime(config)
        accelerator_binding = cache_binding(config, accelerator)
        self.assertNotEqual(accelerator_binding, cpu_binding)
        with (
            patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True),
            patch("imperium.pilot.model_runtime.subprocess.Popen") as launch,
        ):
            _launch_native(default, 8089, {})
            cpu = launch.call_args.args[0]
            self.assertNotIn("--device", cpu)
            self.assertEqual(cpu[cpu.index("--n-gpu-layers") + 1], "0")
            _launch_native(accelerator, 8089, {})
            gpu = launch.call_args.args[0]
            self.assertEqual(gpu[gpu.index("--host") + 1], "127.0.0.1")
            self.assertEqual(gpu[gpu.index("--n-gpu-layers") + 1], "99")
            self.assertEqual(gpu[gpu.index("--device") + 1], "Vulkan0")
            self.assertIn("--offline", gpu)
        for change in ({"device": "Vulkan1"}, {"layers": 8}, {"backend_sha256": "d" * 64}):
            runtime["vulkan"] = VULKAN | change
            self.assertNotEqual(cache_binding(config, read_model_runtime(config)), accelerator_binding)

    @unittest.skipUnless(os.name == "nt", "Windows runtime only")
    def test_managed_vulkan_rejects_unpinned_backend_before_launch(self):
        config = configuration()
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as temp:
            executable = Path(temp) / "llama-server.exe"
            model = Path(temp) / "fixture.gguf"
            executable.write_bytes(b"executable fixture")
            model.write_bytes(b"model fixture")
            executable.with_name("ggml-vulkan.dll").write_bytes(b"unexpected DLL")
            config["reasoning"]["local_runtime"].update(
                executable=str(executable),
                model_file=str(model),
                executable_sha256=hashlib.sha256(executable.read_bytes()).hexdigest(),
                model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
                vulkan=VULKAN,
            )
            with (
                patch.dict(os.environ, {"VANCE_LOCAL_MODEL_KEY": "k" * 32}),
                patch("imperium.pilot.model_runtime.WindowsLifetime") as lifetime,
                self.assertRaisesRegex(ValueError, "local-model-artifact-hash-mismatch"),
            ):
                run_model(config, stop)
            lifetime.assert_not_called()

    def test_rejects_remote_or_ambiguous_launch_configuration(self):
        self.assertIsNone(read_model_runtime({}))
        for endpoint in (
            "https://127.0.0.1:8089/v1/chat/completions",
            "http://example.com:8089/v1/chat/completions",
            "http://127.0.0.1:8089/v1/chat/completions?x=y",
            "http://user@127.0.0.1:8089/v1/chat/completions",
        ):
            config = configuration()
            config["reasoning"]["endpoint"] = endpoint
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                read_model_runtime(config)
        for field, value in (
            ("extra_args", ["--host", "0.0.0.0"]),
            ("threads", True),
            ("context_size", 100000),
            ("batch_size", False),
            ("batch_size", 0),
            ("batch_size", DEFAULT_BATCH_SIZE + 1),
            ("vulkan", None),
            ("vulkan", {"device": "Vulkan0"}),
            ("vulkan", VULKAN | {"device": "--host"}),
            ("vulkan", VULKAN | {"device": "Vulkan0,CPU"}),
            ("vulkan", VULKAN | {"layers": 0}),
            ("vulkan", VULKAN | {"layers": True}),
            ("vulkan", VULKAN | {"layers": 129}),
            ("vulkan", VULKAN | {"backend_sha256": "not a pin"}),
            ("vulkan", VULKAN | {"extra_args": []}),
            ("model_sha256", "invalid"),
            ("executable", "relative.exe"),
        ):
            config = configuration()
            config["reasoning"]["local_runtime"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                read_model_runtime(config)
        config = configuration()
        config["reasoning"]["api_key_env"] = "VANCE_GOOGLE_ENCRYPTION_KEY"
        with self.assertRaises(ValueError):
            read_model_runtime(config)

    def test_hash_validation_and_cancellation(self):
        with tempfile.TemporaryDirectory() as directory:
            asset = Path(directory) / "asset"
            asset.write_bytes(b"pinned test asset")
            stop = threading.Event()
            self.assertTrue(_verify_file(asset, hashlib.sha256(asset.read_bytes()).hexdigest(), stop))
            with self.assertRaises(ValueError):
                _verify_file(asset, "a" * 64, stop)
            stop.set()
            self.assertFalse(_verify_file(asset, "a" * 64, stop))

    def test_environment_excludes_other_credentials_and_runtime_overrides(self):
        with patch.dict(
            os.environ,
            {
                "VANCE_LOCAL_MODEL_KEY": "a" * 32,
                "VANCE_GOOGLE_ENCRYPTION_KEY": "secret",
                "TWILIO_AUTH_TOKEN": "secret",
                "LLAMA_ARG_HOST": "0.0.0.0",
            },
        ):
            environment = _environment(read_model_runtime(configuration()))
        self.assertEqual(environment["LLAMA_API_KEY"], "a" * 32)
        self.assertNotIn("VANCE_GOOGLE_ENCRYPTION_KEY", environment)
        self.assertNotIn("TWILIO_AUTH_TOKEN", environment)
        self.assertNotIn("LLAMA_ARG_HOST", environment)

    def test_health_requires_authenticated_exact_model_alias_and_bounded_object(self):
        responses = {"/health": {"status": "ok"}, "/v1/models": {"data": [{"id": "vance-local"}]}}
        statuses = {"/health": 200, "/v1/models": 200}
        authorization = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                authorization.append(self.headers.get("Authorization"))
                body = json.dumps(responses[self.path]).encode()
                self.send_response(statuses[self.path])
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            config = configuration(server.server_port)
            environment = {"VANCE_LOCAL_MODEL_KEY": "a" * 32}
            self.assertTrue(model_health(config, environment=environment)["ready"])
            self.assertEqual(authorization, ["Bearer " + "a" * 32] * 2)
            responses["/v1/models"] = {"data": [{"id": "another-model"}]}
            for path, status, payload, state in (
                ("/v1/models", 200, responses["/v1/models"], "model-alias-mismatch"),
                ("/v1/models", 403, {"token": "fixture-private"}, "models-authorization-rejected"),
                ("/health", 503, {"status": "fixture-private"}, "health-unavailable"),
                ("/health", 200, [], "health-invalid-response"),
                ("/health", 200, {"status": "x" * 16385}, "health-invalid-response"),
            ):
                with self.subTest(state=state):
                    statuses[path] = status
                    responses[path] = payload
                    self.assertEqual(
                        model_health(config, environment=environment),
                        {"configured": True, "ready": False, "state": state},
                    )
            self.assertEqual(model_health(config, environment={})["state"], "key-unavailable")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)

    @unittest.skipUnless(os.name == "nt", "Windows Job Object behavior")
    def test_wrapper_death_kills_native_descendant_and_normal_disarm_exits_cleanly(self):
        # Run in a separate actual interpreter: assigning this unittest runner to
        # a kill-on-close job would broaden ownership beyond the test.
        executable, environment = sys.executable, os.environ.copy()
        if sys.executable != sys._base_executable:
            executable = sys._base_executable
            environment["__PYVENV_LAUNCHER__"] = sys.executable
        code = r"""
import ctypes,json,subprocess,sys,time
from imperium.pilot.model_runtime import WindowsLifetime
lifetime=WindowsLifetime()
child=subprocess.Popen([sys._base_executable, '-c', 'import time; time.sleep(60)'], creationflags=subprocess.CREATE_NO_WINDOW)
print(json.dumps({'pid':child.pid}),flush=True)
if sys.argv[1]=='normal':
    child.terminate();child.wait(5);lifetime.close()
else:
    time.sleep(60)
"""
        normal = subprocess.run(
            [executable, "-c", code, "normal"], env=environment, capture_output=True, text=True, timeout=8
        )
        self.assertEqual(normal.returncode, 0, normal.stderr)
        wrapper = subprocess.Popen(
            [executable, "-c", code, "abrupt"], env=environment, stdout=subprocess.PIPE, text=True
        )
        handle = None
        kernel = __import__("ctypes").WinDLL("kernel32", use_last_error=True)
        from ctypes import wintypes

        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        try:
            pid = json.loads(wrapper.stdout.readline())["pid"]
            handle = kernel.OpenProcess(0x100000, False, pid)
            self.assertTrue(handle)
            wrapper.kill()
            wrapper.wait(5)
            self.assertEqual(kernel.WaitForSingleObject(handle, 5000), 0)
        finally:
            if wrapper.poll() is None:
                wrapper.kill()
                wrapper.wait(5)
            wrapper.stdout.close()
            if handle:
                kernel.CloseHandle(handle)

    def test_slot_proof_requires_exactly_one_authenticated_idle_slot(self):
        body, status = b"", 200
        observed = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                observed.append((self.path, self.headers.get("Authorization")))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                config = configuration(server.server_port)
                auth = {"VANCE_LOCAL_MODEL_KEY": "a" * 32}
                for payload, status, expected in (
                    (b'[{"is_processing":false}]', 200, True),
                    (b'[{"is_processing":true}]', 200, False),
                    (b'[{"is_processing":0}]', 200, False),
                    (b'[{"is_processing":false},{"is_processing":false}]', 200, False),
                    (b"not json", 200, False),
                    (b" " * 16385, 200, False),
                    (b'[{"is_processing":false}]', 403, False),
                ):
                    body = payload
                    self.assertIs(model_slot_idle(config, environment=auth), expected)
                self.assertFalse(model_slot_idle(config, environment={}))
            finally:
                server.shutdown()
                thread.join(2)
        self.assertEqual(observed, [("/slots", "Bearer " + "a" * 32)] * 7)


if __name__ == "__main__":
    unittest.main()
