import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from imperium.companion import Companion
from imperium.local_model import FixtureCompletion
from imperium.runtime import LocalRuntime, RuntimeFault


class ConversationTests(unittest.TestCase):
    def test_success_uses_previous_exchange_but_never_dispatches_actions(self):
        runtime = mock.Mock()
        runtime.complete.side_effect = [FixtureCompletion('{"reply":"Hello, Ada."}', 0.1),
                                        FixtureCompletion('{"reply":"You said Ada."}', 0.2)]
        companion = Companion(runtime)
        companion.answer("My name is Ada.")
        answer = companion.answer("What name did I give?")
        instructions, payload = runtime.complete.call_args.args[0].split("\n", 1)
        self.assertTrue(instructions.startswith("You are VANCE,"))
        request = json.loads(payload)
        self.assertEqual(request["history"][0]["content"], "My name is Ada.")
        self.assertEqual(answer["reply"], "You said Ada.")
        self.assertEqual(answer["authority"], "text-only")
        self.assertEqual(runtime.method_calls, [mock.call.complete(mock.ANY), mock.call.complete(mock.ANY)])
        companion.clear()
        self.assertEqual(companion._history, [])

    def test_bad_reply_and_bad_input_do_not_enter_history(self):
        runtime = mock.Mock()
        companion = Companion(runtime)
        for text in ("", " ", "é" * 513, "\ud800", None):
            with self.assertRaises(RuntimeFault):
                companion.answer(text)
        runtime.complete.assert_not_called()
        for content in ('{"reply":"ok","action":"book"}', '{"reply":"a","reply":"b"}',
                        '{"reply":"\u200b","tool":"shell"}', '{"reply":12}', '{"reply":""}'):
            runtime.complete.return_value = FixtureCompletion(content, 0.1)
            with self.assertRaisesRegex(RuntimeFault, "reply-format"):
                companion.answer("synthetic")
        self.assertEqual(companion._history, [])

    def test_clear_discards_an_already_running_reply(self):
        entered, release = threading.Event(), threading.Event()
        errors = []
        def complete(_):
            entered.set()
            self.assertTrue(release.wait(3))
            return FixtureCompletion('{"reply":"late"}', 0.1)
        runtime = mock.Mock(complete=complete)
        companion = Companion(runtime)
        def run():
            try:
                companion.answer("synthetic")
            except RuntimeFault as error:
                errors.append(str(error))
        thread = threading.Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(3))
            with self.assertRaisesRegex(RuntimeFault, "chat-busy"):
                companion.answer("second")
            companion.clear()
        finally:
            release.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, ["conversation-cleared"])
        self.assertEqual(companion._history, [])

    def test_history_budget_preserves_current_message_and_whole_exchanges(self):
        runtime = mock.Mock()
        runtime.complete.return_value = FixtureCompletion(json.dumps({"reply": "x" * 2000}), 0.1)
        companion = Companion(runtime)
        for _ in range(8):
            companion.answer("q" * 1000)
        prompts = [call.args[0] for call in runtime.complete.call_args_list]
        self.assertTrue(all(len(prompt.encode("utf-8")) <= 7500 for prompt in prompts))
        last = json.loads(prompts[-1].split("\n", 1)[1])
        self.assertEqual(last["user"], "q" * 1000)
        self.assertEqual(len(last["history"]) % 2, 0)


class RuntimeLifecycleTests(unittest.TestCase):
    def test_stop_during_verification_prevents_later_process_creation(self):
        runtime = LocalRuntime()
        entered, release = threading.Event(), threading.Event()
        def verify():
            entered.set()
            self.assertTrue(release.wait(3))
            return Path("unused-binary"), Path("unused-model")
        with mock.patch.object(runtime, "_verify", side_effect=verify), \
             mock.patch("imperium.runtime.subprocess.Popen") as launch:
            self.assertEqual(runtime.start()["state"], "loading")
            self.assertTrue(entered.wait(3))
            self.assertEqual(runtime.stop()["state"], "stopped")
            release.set()
            runtime._worker.join(3)
            launch.assert_not_called()
        runtime.close()

    def test_stop_discards_late_completion_and_releases_serial_owner(self):
        runtime = LocalRuntime()
        runtime._state, runtime._port, runtime._key = "ready", 12345, "a" * 64
        entered, release = threading.Event(), threading.Event()
        errors = []
        def complete(*_):
            entered.set()
            self.assertTrue(release.wait(3))
            return FixtureCompletion('{"reply":"late"}', 0.1)
        def run():
            try:
                runtime.complete("synthetic")
            except RuntimeFault as error:
                errors.append(str(error))
        with mock.patch("imperium.runtime.complete_fixture", side_effect=complete):
            thread = threading.Thread(target=run)
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaisesRegex(RuntimeFault, "model-busy"):
                    runtime.complete("second")
                runtime.stop()
            finally:
                release.set()
                thread.join(3)
        self.assertEqual(errors, ["stale-response"])
        with self.assertRaisesRegex(RuntimeFault, "model-not-ready"):
            runtime.complete("after-stop")

    def test_corrupt_runtime_is_refused_before_subprocess(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evidence").mkdir()
            payload = root / ".runtime-review/llama-b11669/llama-server"
            payload.parent.mkdir(parents=True)
            payload.write_bytes(b"corrupt synthetic executable")
            manifest = {"llama-b11669/llama-server": "0" * 64}
            manifest.update({"llama-b11669/unused-" + str(n): "0" * 64 for n in range(41)})
            (root / "evidence/runtime-files.json").write_text(json.dumps(manifest))
            runtime = LocalRuntime()
            with mock.patch("imperium.runtime.ROOT", root), \
                 mock.patch("imperium.runtime.subprocess.Popen") as launch:
                runtime.start()
                runtime._worker.join(3)
                self.assertEqual(runtime.status()["state"], "error")
                self.assertEqual(runtime.status()["reason"], "runtime-digest")
                launch.assert_not_called()
            runtime.close()


if __name__ == "__main__":
    unittest.main()
