"""Refused creation must publish a stable unavailable phase, never starting."""
import unittest
from unittest.mock import patch
from imperium.runtime import RuntimeFault
from tools.owned_state import StateLease
from tests.test_owned_runtime import RuntimeTests as _Fixtures

class CreatePhaseTests(unittest.TestCase):
    setUp=_Fixtures.setUp
    fake=_Fixtures.fake
    controller=_Fixtures.controller
    def prepare(self):return self.controller(self.fake('import time;time.sleep(30)'))
    def test_existing_state_refusal_is_stable_and_preserves_canary(self):
        c=self.prepare();self.state.mkdir(mode=0o700)
        canary=self.state/'unrelated';canary.write_bytes(b'synthetic-preserve')
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(RuntimeFault):c.start()
            spawn.assert_not_called()
        self.assertEqual(c.status()['phase'],'cleanup-uncertain')
        self.assertFalse(c.status()['owned_handle']);self.assertIsNone(c.status()['url'])
        self.assertEqual(canary.read_bytes(),b'synthetic-preserve')
        self.assertEqual([p.name for p in self.state.iterdir()],['unrelated'])
    def test_creation_interrupt_propagates_with_stable_unavailable_phase(self):
        c=self.prepare()
        with patch.object(StateLease,'create',side_effect=KeyboardInterrupt()),patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(KeyboardInterrupt):c.start()
            spawn.assert_not_called()
        self.assertEqual(c.status()['phase'],'cleanup-uncertain')
        with self.assertRaises(RuntimeFault):c.start()
        self.assertFalse(self.state.exists())

del _Fixtures
