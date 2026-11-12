"""Synthetic launcher only; these tests never start Chrome or use an account."""
import subprocess
import threading
import unittest
from unittest import mock

from imperium.browser_navigation import BrowserNavigation, explicit_request, ARGV
from imperium.runtime import RuntimeFault


class Child:
    def __init__(self, result=0): self.result=result;self.killed=False
    def wait(self, timeout=None):
        if isinstance(self.result,Exception):raise self.result
        return self.result
    def kill(self):self.killed=True;self.result=0


class BrowserNavigationTests(unittest.TestCase):
    def test_explicit_text_only_no_negation_quote_or_appended_url(self):
        for text in ['Open DoorDash in Chrome.', 'take me to doordash!', ' OPEN DOORDASH ']:
            self.assertTrue(explicit_request(text))
        for text in [None, 'Can you open DoorDash?', 'Do not open DoorDash', '"Open DoorDash"',
                     'Open DoorDash https://evil.invalid', 'Open DoorDash\x00','Open DoorDash then buy dinner']:
            self.assertFalse(explicit_request(text))
        spawn=mock.Mock();nav=BrowserNavigation(spawn)
        with self.assertRaisesRegex(RuntimeFault,'browser-explicit-request'):nav.prepare('Can you open DoorDash?')
        spawn.assert_not_called()

    def test_prepare_dispatch_and_replay_are_separate_and_host_owned(self):
        spawn=mock.Mock(return_value=Child());nav=BrowserNavigation(spawn)
        prepared=nav.prepare('Open DoorDash');spawn.assert_not_called()
        prepared['url']='https://evil.invalid'
        result=nav.launch(prepared['id']);again=nav.launch(prepared['id'])
        self.assertEqual(result,again);self.assertEqual(result['status'],'launch-requested')
        self.assertEqual(result['url'],'https://www.doordash.com/')
        self.assertEqual(result['page'],'not-observed');self.assertEqual(result['session'],'not-inspected')
        self.assertEqual(spawn.call_count,1)
        with self.assertRaisesRegex(RuntimeFault,'browser-operation'):nav.launch('unknown')
        self.assertEqual(BrowserNavigation()._operations,{})

    def test_cancel_close_gate_and_repeat_have_no_second_dispatch(self):
        spawn=mock.Mock(return_value=Child());nav=BrowserNavigation(spawn)
        old=nav.prepare('Open DoorDash');nav.cancel()
        self.assertEqual(nav.launch(old['id'])['status'],'not-sent');spawn.assert_not_called()
        new=nav.prepare('Open DoorDash');nav.close()
        self.assertEqual(nav.launch(new['id'])['status'],'not-sent')
        with self.assertRaisesRegex(RuntimeFault,'browser-closed'):nav.prepare('Open DoorDash')
        nav.cancel()
        with self.assertRaisesRegex(RuntimeFault,'browser-closed'):nav.prepare('Open DoorDash')

    def test_cancel_after_dispatch_cannot_retract_launch(self):
        entered,release=threading.Event(),threading.Event();results=[]
        class Paused(Child):
            def wait(self,timeout=None):entered.set();release.wait(2);return 0
        spawn=mock.Mock(return_value=Paused());nav=BrowserNavigation(spawn)
        p=nav.prepare('Open DoorDash')
        thread=threading.Thread(target=lambda:results.append(nav.launch(p['id'])))
        thread.start();self.assertTrue(entered.wait(2))
        try:
            replay=nav.launch(p['id']);self.assertEqual(replay['status'],'launch-pending')
            nav.cancel()
        finally:release.set();thread.join(2)
        self.assertFalse(thread.is_alive());self.assertEqual(spawn.call_count,1)
        self.assertEqual(results[0]['status'],'launch-requested')
        self.assertEqual(results[0]['desired'],'canceled')

    def test_failures_timeout_and_bounds_never_retry(self):
        for child,status in [(Child(1),'launch-unavailable'),
            (Child(subprocess.TimeoutExpired('synthetic',3)),'launch-uncertain'),
            (Child(OSError('PRIVATE_WAIT_CANARY')),'launch-uncertain')]:
            spawn=mock.Mock(return_value=child);nav=BrowserNavigation(spawn);p=nav.prepare('Open DoorDash')
            self.assertEqual(nav.launch(p['id'])['status'],status)
            self.assertEqual(nav.launch(p['id'])['status'],status);self.assertEqual(spawn.call_count,1)
            if status == 'launch-uncertain':self.assertTrue(child.killed)
        spawn=mock.Mock(side_effect=OSError('PRIVATE_ERROR_CANARY'));nav=BrowserNavigation(spawn)
        self.assertNotIn('PRIVATE_ERROR_CANARY',str(nav.launch(nav.prepare('Open DoorDash')['id'])))
        nav=BrowserNavigation(spawn)
        for _ in range(64):nav.prepare('Open DoorDash')
        with self.assertRaisesRegex(RuntimeFault,'browser-session-limit'):nav.prepare('Open DoorDash')
        spawn.assert_called_once()

    def test_default_launcher_uses_only_fixed_argv_and_minimal_environment(self):
        nav=BrowserNavigation()
        with mock.patch('imperium.browser_navigation.subprocess.Popen',return_value=Child()) as popen:
            nav.launch(nav.prepare('Open DoorDash')['id'])
        args,kwargs=popen.call_args
        self.assertEqual(args,(ARGV,));self.assertFalse(kwargs['shell'])
        self.assertEqual(kwargs['env'],{'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8'})
