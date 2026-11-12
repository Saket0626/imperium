"""Peer probes for the scoped consent+inbox composition. Synthetic only.

Disposable Broker directories; in-process receiver (no sockets); bounded waits
only. Local consent is not a browser/OS/account permission or identity proof.
"""
import tempfile
import threading
import unittest

from imperium.broker import Broker
from imperium.browser_read_consent import BrowserReadConsentFault
from imperium.browser_selection import BrowserSelectionFault
from imperium.scoped_browser_selection import ScopedBrowserSelection
from imperium.selection_wire import SelectionReceiver
from tests.test_browser_selection import packet

ORIGIN = 'https://canvas.example.test'
EXTENSION = 'chrome-extension://' + 'a' * 32 + '/'
FAULTS = (BrowserSelectionFault, BrowserReadConsentFault)


class PeerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-scoped-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.consent_now, self.preview_now = 0, 0
        self.consent_hook = self.preview_hook = None
        def consent_clock():
            if self.consent_hook:
                hook, self.consent_hook = self.consent_hook, None
                hook()
            return self.consent_now
        def preview_clock():
            if self.preview_hook:
                hook, self.preview_hook = self.preview_hook, None
                hook()
            return self.preview_now
        self.scoped = ScopedBrowserSelection(self.broker, ORIGIN, consent_clock, preview_clock)
        self.addCleanup(self.scoped.close)

    def sources(self):
        # inspect_state defaults to limit=50; request the maximum and refuse truncation.
        state = self.broker.inspect_state(100)
        self.assertFalse(state['truncated']['sources'])
        return state['sources']

    def offer(self, text=None):
        value = packet()
        if text:
            value = dict(value, text=text)
        return self.scoped.offer(value)['id']


class RenewalAndReentrancyTests(PeerBase):
    def test_bare_out_of_band_reissue_without_revoke_still_stales_the_pending_source(self):
        self.scoped.issue(True, True)
        old = self.offer()
        self.scoped.consent.issue(True, True)            # renewal only: epoch bumps, still active
        self.assertTrue(self.scoped.permission()['available'])
        self.assertEqual(self.scoped.pending()['status'], 'browser-selection-none')
        with self.assertRaises(BrowserSelectionFault):
            self.scoped.confirm(old, True, True)
        fresh = self.offer()
        self.assertTrue(self.scoped.confirm(fresh, True, True)['eligible'])
        self.assertEqual(len(self.sources()), 1)

    def test_consent_clock_reentrancy_during_confirm_never_admits_or_recurses(self):
        for action in ('revoke', 'issue', 'offer', 'confirm', 'consent-issue'):
            self.setUp()
            self.scoped.issue(True, True)
            identity = self.offer()
            calls = []
            def hook(action=action, identity=identity):
                try:
                    if action == 'revoke': self.scoped.revoke()
                    elif action == 'issue': self.scoped.issue(True, True)
                    elif action == 'offer': self.scoped.offer(packet())
                    elif action == 'confirm': self.scoped.confirm(identity, True, True)
                    else: self.scoped.consent.issue(True, True)
                    calls.append('returned')
                except FAULTS:
                    calls.append('refused')
            self.consent_hook = hook
            try:
                result = self.scoped.confirm(identity, True, True)
            except FAULTS:
                result = None
            if action == 'revoke':
                self.assertEqual(calls, ['returned'])
                self.assertIsNone(result)
                self.assertEqual(self.sources(), [])
            else:
                # Nested group work is refused by the working guard, and a reentrant
                # consent.issue() by consent's own checking guard (no renewal occurs),
                # so the outer, still-valid confirm commits exactly once.
                self.assertEqual(calls, ['refused'], action)
                self.assertTrue(result['eligible'], action)
                self.assertEqual(len(self.sources()), 1, action)

    def test_harmless_reentrant_reads_in_preview_clock_do_not_falsely_refuse(self):
        self.scoped.issue(True, True)
        identity = self.offer()
        seen = {}
        def hook():
            seen['pending'] = self.scoped.pending()
            seen['permission'] = self.scoped.permission()
            seen['stale-cancel'] = self.scoped.cancel(identity='00000000-0000-4000-8000-000000000000')
        self.preview_hook = hook
        receipt = self.scoped.confirm(identity, True, True)
        self.assertTrue(receipt['eligible'])
        self.assertEqual(seen['pending'], {'status': 'browser-selection-unavailable'})
        self.assertEqual(seen['permission'], {'origin': ORIGIN, 'available': False})
        self.assertEqual(seen['stale-cancel'], {'status': 'browser-selection-stale'})
        self.assertEqual(len(self.sources()), 1)

    def test_close_from_preview_clock_during_confirm_is_terminal_with_no_commit(self):
        self.scoped.issue(True, True)
        identity = self.offer()
        self.preview_hook = self.scoped.close
        with self.assertRaises(BrowserSelectionFault):
            self.scoped.confirm(identity, True, True)
        self.assertEqual(self.sources(), [])
        self.assertEqual(self.scoped.snapshot()['phase'], 'closed')
        with self.assertRaises(BrowserReadConsentFault):
            self.scoped.issue(True, True)
        with self.assertRaises(BrowserSelectionFault):
            self.scoped.offer(packet())


class IdentityTests(PeerBase):
    def test_replaced_wrong_type_and_failed_confirms(self):
        self.scoped.issue(True, True)
        first = self.offer('first')
        second = self.offer('second')                   # replaces the single pending preview
        self.assertEqual(self.scoped.pending()['id'], second)
        # Guaranteed-wrong forms only: uppercase is added just when it actually differs.
        wrong = [first, None, 1, second + ' ', second[:-1] + ('0' if second[-1] != '0' else '1')]
        if second.upper() != second:
            wrong.append(second.upper())
        for identity in wrong:
            with self.assertRaises(BrowserSelectionFault):
                self.scoped.confirm(identity, True, True)
        self.assertEqual(self.scoped.pending()['id'], second)   # wrong ids never consume
        with self.assertRaises(BrowserSelectionFault):
            self.scoped.confirm(second, False, True)
        # Recorded: a failed confirm with the RIGHT id is one-shot and consumes the preview.
        self.assertEqual(self.scoped.pending()['status'], 'browser-selection-none')
        third = self.offer('third')
        self.assertTrue(self.scoped.confirm(third, True, True)['eligible'])
        with self.assertRaises(BrowserSelectionFault):
            self.scoped.confirm(third, True, True)
        self.assertEqual(len(self.sources()), 1)


class ConcurrencyTests(PeerBase):
    def test_bounded_concurrent_issue_revoke_offer_confirm_keeps_commit_accounting(self):
        stop = threading.Event()
        successes, unexpected = [], []
        def confirmer():
            while not stop.is_set() and len(successes) < 80:   # stay under the 100-row listing bound
                try:
                    identity = self.offer()
                    receipt = self.scoped.confirm(identity, True, True)
                    successes.append(receipt['source_id'])
                except FAULTS:
                    pass
                except Exception as error:
                    unexpected.append(type(error).__name__)
        def churn(fn):
            def run():
                while not stop.is_set():
                    try:
                        fn()
                    except FAULTS:
                        pass
                    except Exception as error:
                        unexpected.append(type(error).__name__)
            return run
        self.scoped.issue(True, True)
        threads = [threading.Thread(target=confirmer, daemon=True) for _ in range(3)]
        threads += [threading.Thread(target=churn(lambda: self.scoped.issue(True, True)), daemon=True),
                    threading.Thread(target=churn(self.scoped.revoke), daemon=True),
                    threading.Thread(target=churn(lambda: self.scoped.consent.issue(True, True)), daemon=True)]
        for thread in threads:
            thread.start()
        threading.Event().wait(0.4)
        stop.set()
        for thread in threads:
            thread.join(3)
            self.assertFalse(thread.is_alive(), 'possible deadlock')
        self.assertEqual(unexpected, [])
        self.assertEqual(sorted(s['id'] for s in self.sources()), sorted(successes))


class ReceiverIntegrationTests(PeerBase):
    def test_receiver_close_waits_for_an_in_flight_confirm_without_deadlock(self):
        receiver = SelectionReceiver(EXTENSION, self.scoped, clock=lambda: 0)
        self.scoped.issue(True, True)
        session = receiver.connect(EXTENSION)['session']
        receipt = receiver.offer(session, '11111111-2222-4333-8444-555555555555', packet())
        preview = receipt['preview_id']
        entered, release = threading.Event(), threading.Event()
        def hook():
            entered.set()
            release.wait(3)                              # bounded; holds the group lock meanwhile
        self.preview_hook = hook
        outcome = {}
        def confirm():
            try:
                outcome['confirm'] = self.scoped.confirm(preview, True, True)['eligible']
            except FAULTS:
                outcome['confirm'] = 'refused'
        confirmer = threading.Thread(target=confirm, daemon=True)
        confirmer.start()
        self.assertTrue(entered.wait(3))
        closer = threading.Thread(target=receiver.close, daemon=True)   # receiver -> group order
        closer.start()
        closer.join(0.2)
        self.assertTrue(closer.is_alive())               # waits for the group lock, not a join
        release.set()
        confirmer.join(3)
        closer.join(3)
        self.assertFalse(confirmer.is_alive() or closer.is_alive(), 'deadlock')
        self.assertEqual(outcome['confirm'], True)       # serialized: the in-flight commit completes
        self.assertEqual(len(self.sources()), 1)
        self.assertEqual(self.scoped.pending()['status'], 'browser-selection-none')
        with self.assertRaises(Exception):
            receiver.offer(session, '11111111-2222-4333-8444-666666666666', packet())


if __name__ == '__main__':
    unittest.main()
