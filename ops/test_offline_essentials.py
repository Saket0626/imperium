"""No-model Essentials launcher and admission guard unit checks."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from imperium.pilot import local_voice
from imperium.pilot.supervision import RuntimeLock
import run_offline_essentials as essentials
import run_shared_voice_studio as studio


class LocalEssentialsTests(unittest.TestCase):
    def test_explicit_mode_rejects_non_offline_or_audio_modes_before_config_read(self):
        base=["--config","nonexistent-fixture.json","--account","fixture","--url-file","not-created.url","--local-essentials"]
        valid=["--no-model","--owner-local-review","--owner-offline"]
        for flags in ([],valid[1:],valid[:2],valid+["--asr-model","asr"],
                      valid+["--local-speech-port","43210"],valid+["--activity-model","activity"]):
            with self.subTest(flags=flags),redirect_stderr(StringIO()),self.assertRaises(SystemExit) as caught:
                local_voice.main(base+flags)
            self.assertEqual(caught.exception.code,2)

    def test_held_studio_lock_denies_new_launcher_before_owner_read(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            args=essentials.parser().parse_args(["--config","unused.json","--account","fixture"])
            owner=RuntimeLock(root/"studio.lock")
            self.assertTrue(owner.claim())
            try:
                with patch.object(studio,"STUDIO",root),patch.object(studio,"read_owner_state") as read,patch.object(studio,"start_process") as launch:
                    with self.assertRaisesRegex(studio.StudioError,"another-owned-studio-is-running"):
                        essentials.run(args,threading.Event(),{})
                    read.assert_not_called()
                    launch.assert_not_called()
            finally:
                owner.close()

    def test_held_worker_lock_denies_new_launcher_without_native_or_provider_start(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            args=essentials.parser().parse_args(["--config","unused.json","--account","fixture"])
            state=root/"state"
            owner=RuntimeLock(state/"runtime/worker.lock")
            self.assertTrue(owner.claim())
            try:
                with patch.object(studio,"STUDIO",root/"studio"),patch.object(studio,"read_owner_state",return_value=state),patch.object(studio,"start_process") as launch:
                    with self.assertRaisesRegex(studio.StudioError,"owner-dispatch-worker-is-active"):
                        essentials.run(args,threading.Event(),{})
                    launch.assert_not_called()
            finally:
                owner.close()


if __name__=="__main__":
    unittest.main()
