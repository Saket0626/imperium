"""Lifecycle gaps around attach, cleanup, manifests, and late replies.

Synthetic doubles only. No model process and no private runtime files.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from imperium.companion import Companion
from imperium.local_model import FixtureCompletion
from imperium.runtime import LocalRuntime, RuntimeFault


class _Process:
    def __init__(self, waits_before_reap=0):
        self.returncode = None
        self.signals = []
        self.waits = 0
        self.waits_before_reap = waits_before_reap

    def poll(self):
        return self.returncode

    def terminate(self):
        self.signals.append("term")
        if self.waits_before_reap == 0:
            self.returncode = 1

    def kill(self):
        self.signals.append("kill")
        if self.waits_before_reap == 0:
            self.returncode = 1

    def wait(self, timeout=None):
        self.waits += 1
        if self.waits <= self.waits_before_reap:
            raise subprocess.TimeoutExpired("synthetic", timeout)
        self.returncode = -9
        return self.returncode


class _Directory:
    def __init__(self, prefix):
        self.name = tempfile.mkdtemp(prefix=prefix)
        self.cleaned = False

    def cleanup(self):
        if self.cleaned:
            return
        self.cleaned = True
        shutil.rmtree(self.name)


def _fast_clock():
    ticks = {"count": 0}

    def monotonic():
        ticks["count"] += 1
        return 1000 * ticks["count"]

    return monotonic


class CompanionReviewTests(unittest.TestCase):
    def test_stop_after_the_subprocess_is_attached_stays_stopped(self):
        runtime = LocalRuntime()
        attached = threading.Event()
        release = threading.Event()
        process = _Process()
        folders = []

        def launch(*_args, **_kwargs):
            attached.set()
            return process

        def probe(_port, _key, _path):
            release.wait(3)
            return None

        def directory(prefix):
            folder = _Directory(prefix)
            folders.append(folder)
            return folder

        with mock.patch.object(runtime, "_verify", return_value=(Path("binary"), Path("model"))), \
             mock.patch("imperium.runtime.subprocess.Popen", side_effect=launch), \
             mock.patch.object(runtime, "_probe", side_effect=probe), \
             mock.patch("imperium.runtime.tempfile.TemporaryDirectory", side_effect=directory):
            self.assertEqual(runtime.start()["state"], "loading")
            self.assertTrue(attached.wait(3))
            for _ in range(50):
                if runtime._process is not None:
                    break
                threading.Event().wait(0.01)
            self.assertIs(runtime._process, process)
            self.assertEqual(runtime.stop()["state"], "stopped")
            release.set()
            runtime._worker.join(3)
        self.assertFalse(runtime._worker.is_alive())
        self.assertEqual(runtime.status()["state"], "stopped")
        self.assertIsNone(runtime.status()["reason"])
        self.assertIsNotNone(process.poll())
        self.assertEqual(folders[0].cleaned, True)
        self.assertFalse(os.path.exists(folders[0].name))

    def test_disabled_tool_route_cleans_the_attached_process(self):
        runtime = LocalRuntime()
        process = _Process()
        folders = []

        def probe(_port, _key, path):
            return 200 if path == "/health" else 200

        with mock.patch.object(runtime, "_verify", return_value=(Path("binary"), Path("model"))), \
             mock.patch("imperium.runtime.subprocess.Popen", return_value=process), \
             mock.patch.object(runtime, "_probe", side_effect=probe), \
             mock.patch("imperium.runtime.tempfile.TemporaryDirectory",
                        side_effect=lambda prefix: folders.append(_Directory(prefix)) or folders[-1]):
            runtime.start()
            runtime._worker.join(3)
        self.assertEqual(runtime.status()["reason"], "tools-not-disabled")
        self.assertIsNotNone(process.poll())
        self.assertTrue(folders[0].cleaned)
        self.assertFalse(os.path.exists(folders[0].name))

    def test_unreaped_process_is_not_abandoned_when_wait_times_out(self):
        runtime = LocalRuntime()
        process = _Process(waits_before_reap=2)
        folders = []
        errors = []
        previous = threading.excepthook
        threading.excepthook = lambda args: errors.append(type(args.exc_value).__name__)
        self.addCleanup(setattr, threading, "excepthook", previous)
        with mock.patch.object(runtime, "_verify", return_value=(Path("binary"), Path("model"))), \
             mock.patch("imperium.runtime.subprocess.Popen", return_value=process) as launch, \
             mock.patch.object(runtime, "_probe", return_value=None), \
             mock.patch("imperium.runtime.time.monotonic", side_effect=_fast_clock()), \
             mock.patch("imperium.runtime.time.sleep"), \
             mock.patch("imperium.runtime.tempfile.TemporaryDirectory",
                        side_effect=lambda prefix: folders.append(_Directory(prefix)) or folders[-1]):
            runtime.start()
            runtime._worker.join(3)
            self.assertEqual(errors, [])
            self.assertEqual(launch.call_count, 1)
            if process.poll() is None:
                refused = []
                attempt = threading.Thread(target=lambda: refused.append(runtime.start()), daemon=True)
                attempt.start()
                attempt.join(1)
                self.assertFalse(attempt.is_alive())
                self.assertNotEqual(refused[0]["state"], "loading")
                self.assertEqual(launch.call_count, 1)
                runtime.stop()
            self.assertIsNotNone(process.poll())
            self.assertEqual(runtime.start()["state"], "loading")
            runtime._worker.join(3)
            self.assertEqual(launch.call_count, 2)
        self.assertTrue(folders[0].cleaned)
        self.assertFalse(os.path.exists(folders[0].name))

    def test_stop_during_blocked_verification_rejects_another_start(self):
        runtime = LocalRuntime()
        entered, release = threading.Event(), threading.Event()
        verifies = []
        launches = []

        def verify():
            verifies.append(threading.get_ident())
            entered.set()
            self.assertTrue(release.wait(3))
            return Path("binary"), Path("model")

        def launch(*_args, **_kwargs):
            launches.append(threading.get_ident())
            return _Process()

        with mock.patch.object(runtime, "_verify", side_effect=verify), \
             mock.patch("imperium.runtime.subprocess.Popen", side_effect=launch), \
             mock.patch.object(runtime, "_probe", return_value=None), \
             mock.patch("imperium.runtime.time.monotonic", side_effect=_fast_clock()), \
             mock.patch("imperium.runtime.time.sleep"):
            self.assertEqual(runtime.start()["state"], "loading")
            self.assertTrue(entered.wait(3))
            worker = runtime._worker
            try:
                self.assertEqual(runtime.stop()["state"], "stopped")
                refused = []
                attempt = threading.Thread(target=lambda: refused.append(runtime.start()), daemon=True)
                attempt.start()
                attempt.join(1)
                self.assertFalse(attempt.is_alive())
                rejected = refused[0]
                self.assertEqual(len(verifies), 1)
                self.assertIs(runtime._worker, worker)
                self.assertTrue(worker.is_alive())
                self.assertEqual(rejected["state"], "stopped")
                self.assertEqual(rejected["reason"], "runtime-still-stopping")
                self.assertEqual(launches, [])
                release.set()
                worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertEqual(len(verifies), 1)
                self.assertEqual(launches, [])
                self.assertEqual(runtime.start()["state"], "loading")
                runtime._worker.join(3)
                self.assertEqual(len(verifies), 2)
                self.assertEqual(len(launches), 1)
                self.assertIsNot(runtime._worker, worker)
            finally:
                release.set()
                worker.join(3)
                if runtime._worker is not worker:
                    runtime._worker.join(3)

    def test_start_during_blocked_termination_does_not_launch_another_process(self):
        runtime = LocalRuntime()
        attached, wait_entered = threading.Event(), threading.Event()
        allow_reap, probe_release = threading.Event(), threading.Event()
        verifies = []
        launches = []

        class _Held:
            def __init__(self):
                self.returncode = None

            def poll(self):
                return self.returncode

            def terminate(self):
                return None

            def kill(self):
                return None

            def wait(self, timeout=None):
                wait_entered.set()
                if not allow_reap.wait(3):
                    raise subprocess.TimeoutExpired("synthetic", timeout)
                self.returncode = 1
                return self.returncode

        def verify():
            verifies.append(threading.get_ident())
            return Path("binary"), Path("model")

        def launch(*_args, **_kwargs):
            launches.append(_Held())
            attached.set()
            return launches[-1]

        def probe(*_args):
            probe_release.wait(3)
            return None

        folders = []

        def directory(prefix):
            folder = _Directory(prefix)
            folders.append(folder)
            return folder

        with mock.patch.object(runtime, "_verify", side_effect=verify), \
             mock.patch("imperium.runtime.subprocess.Popen", side_effect=launch), \
             mock.patch.object(runtime, "_probe", side_effect=probe), \
             mock.patch("imperium.runtime.time.monotonic", side_effect=_fast_clock()), \
             mock.patch("imperium.runtime.time.sleep"), \
             mock.patch("imperium.runtime.tempfile.TemporaryDirectory", side_effect=directory):
            worker = None
            stopper = None
            try:
                self.assertEqual(runtime.start()["state"], "loading")
                self.assertTrue(attached.wait(3))
                worker = runtime._worker
                stopper = threading.Thread(target=runtime.stop)
                stopper.start()
                self.assertTrue(wait_entered.wait(3))
                refused = []
                attempt = threading.Thread(target=lambda: refused.append(runtime.start()), daemon=True)
                attempt.start()
                attempt.join(1)
                self.assertFalse(attempt.is_alive())
                rejected = refused[0]
                self.assertEqual(len(verifies), 1)
                self.assertEqual(len(launches), 1)
                self.assertIs(runtime._worker, worker)
                self.assertEqual(rejected["state"], "stopping")
                allow_reap.set()
                stopper.join(3)
                probe_release.set()
                worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertFalse(stopper.is_alive())
                self.assertIsNotNone(launches[0].poll())
                self.assertTrue(folders[0].cleaned)
                self.assertEqual(runtime.status()["state"], "stopped")
                self.assertEqual(runtime.start()["state"], "loading")
                runtime._worker.join(3)
                self.assertEqual(len(verifies), 2)
                self.assertEqual(len(launches), 2)
            finally:
                allow_reap.set()
                probe_release.set()
                if stopper is not None:
                    stopper.join(3)
                if worker is not None:
                    worker.join(3)
                if runtime._worker is not None and runtime._worker is not worker:
                    runtime._worker.join(3)
                for folder in folders:
                    folder.cleanup()

    def test_empty_and_escaped_manifests_do_not_start(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evidence").mkdir()
            (root / "evidence/runtime-files.json").write_text("{}")
            runtime = LocalRuntime()
            with mock.patch("imperium.runtime.ROOT", root), \
                 mock.patch("imperium.runtime.subprocess.Popen") as launch:
                runtime.start()
                runtime._worker.join(3)
            self.assertEqual(runtime.status()["reason"], "runtime-manifest")
            launch.assert_not_called()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            review = root / ".runtime-review"
            (review / "llama-b11669").mkdir(parents=True)
            manifest = {}
            server = review / "llama-b11669/llama-server"
            server.write_bytes(b"synthetic-server")
            manifest["llama-b11669/llama-server"] = hashlib.sha256(b"synthetic-server").hexdigest()
            for index in range(40):
                name = "llama-b11669/file-" + str(index)
                (review / name).write_bytes(b"file")
                manifest[name] = hashlib.sha256(b"file").hexdigest()
            outside = root / "secret"
            outside.write_bytes(b"outside-bytes")
            manifest["../secret"] = hashlib.sha256(b"outside-bytes").hexdigest()
            (root / "evidence").mkdir()
            (root / "evidence/runtime-files.json").write_text(json.dumps(manifest))
            runtime = LocalRuntime()
            with mock.patch("imperium.runtime.ROOT", root), \
                 mock.patch("imperium.runtime.subprocess.Popen") as launch:
                runtime.start()
                runtime._worker.join(3)
            self.assertEqual(runtime.status()["reason"], "runtime-path")
            launch.assert_not_called()
            self.assertEqual(outside.read_bytes(), b"outside-bytes")

    def test_clear_does_not_restore_a_prior_exchange_from_a_late_reply(self):
        entered, release = threading.Event(), threading.Event()

        def complete(_prompt):
            entered.set()
            self.assertTrue(release.wait(3))
            return FixtureCompletion('{"reply":"late"}', 0.1)

        companion = Companion(mock.Mock(complete=complete))
        companion._history = [
            {"role": "user", "content": "Ada"},
            {"role": "assistant", "content": "Hi Ada"},
        ]
        errors = []

        def run():
            try:
                companion.answer("synthetic")
            except RuntimeFault as error:
                errors.append(str(error))

        thread = threading.Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(3))
            self.assertEqual(companion.clear(), {"status": "cleared"})
        finally:
            release.set()
            thread.join(3)
        self.assertEqual(errors, ["conversation-cleared"])
        self.assertEqual(companion._history, [])

    def test_stop_discards_the_inflight_turn_and_keeps_the_prior_exchange(self):
        runtime = LocalRuntime()
        runtime._state = "ready"
        runtime._port = 9
        runtime._key = "ab" * 32
        runtime._epoch = 4
        runtime._process = _Process()
        companion = Companion(runtime)
        prior = [
            {"role": "user", "content": "Ada"},
            {"role": "assistant", "content": "Hi Ada"},
        ]
        companion._history = list(prior)
        entered, release = threading.Event(), threading.Event()

        def complete(*_args):
            entered.set()
            self.assertTrue(release.wait(3))
            return FixtureCompletion('{"reply":"late"}', 0.1)

        errors = []

        def run():
            try:
                companion.answer("inflight")
            except RuntimeFault as error:
                errors.append(str(error))

        with mock.patch("imperium.runtime.complete_fixture", side_effect=complete):
            thread = threading.Thread(target=run)
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(runtime.stop()["state"], "stopped")
            finally:
                release.set()
                thread.join(3)
        self.assertEqual(errors, ["stale-response"])
        self.assertEqual(companion._history, prior)

    def test_oversized_exchange_is_dropped_whole_and_a_short_followup_can_see_it(self):
        runtime = mock.Mock()
        huge = "\\" * 2048
        runtime.complete.return_value = FixtureCompletion(json.dumps({"reply": huge}), 0.1)
        companion = Companion(runtime)
        current = '"' * 1024
        companion.answer(current)
        companion.answer(current)
        prompts = [call.args[0] for call in runtime.complete.call_args_list]
        self.assertTrue(all(len(prompt.encode("utf-8")) <= 7500 for prompt in prompts))
        second = json.loads(prompts[1].split("\n", 1)[1])
        self.assertEqual(second["user"], current)
        self.assertEqual(second["history"], [])
        self.assertEqual(len(companion._history), 2)
        runtime.complete.return_value = FixtureCompletion(json.dumps({"reply": "short"}), 0.1)
        companion.answer("hi")
        follow = json.loads(runtime.complete.call_args.args[0].split("\n", 1)[1])
        self.assertEqual(follow["user"], "hi")
        self.assertEqual(follow["history"][1]["content"], huge)
        self.assertEqual(len(follow["history"]) % 2, 0)


if __name__ == "__main__":
    unittest.main()
