"""A locally idle reasoning worker never means the user has left the trial."""
from types import SimpleNamespace
from threading import Event
import unittest

from run_flash_voice_trial import session_retired, wait_retired


class TrialLifecycleTest(unittest.TestCase):
    def test_idle_live_connection_and_prejoin_are_not_retired(self):
        idle=Event()
        idle.set()
        lab=SimpleNamespace(_launch_claimed=False,connection=None,idle=idle,cleanup_stats={})
        self.assertFalse(session_retired(lab))
        lab._launch_claimed=True
        self.assertFalse(session_retired(lab))
        lab.connection=object()
        lab.cleanup_stats['profile_lock']='closed'
        self.assertFalse(session_retired(lab))
        self.assertFalse(wait_retired(lab,timeout=.01))

    def test_only_cleaned_role_and_idle_after_connection_close(self):
        idle=Event()
        lab=SimpleNamespace(_launch_claimed=True,connection=None,idle=idle,cleanup_stats={'profile_lock':'closed'})
        self.assertFalse(session_retired(lab))
        idle.set()
        self.assertTrue(session_retired(lab))
        self.assertTrue(wait_retired(lab))
        lab.cleanup_stats['profile_lock']='failed'
        self.assertFalse(session_retired(lab))


if __name__=='__main__':
    unittest.main()
