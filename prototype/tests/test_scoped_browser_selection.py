"""Synthetic consent/inbox composition; no actual browser or OS access."""
import tempfile
import threading
import unittest
from unittest import mock
from imperium.broker import Broker
from imperium.browser_selection import BrowserSelectionFault
from imperium.browser_read_consent import BrowserReadConsentFault
from imperium.scoped_browser_selection import ScopedBrowserSelection
from imperium.selection_wire import SelectionConnection, SelectionReceiver
from imperium.runtime import RuntimeFault
from tests.test_browser_selection import packet

ORIGIN='https://canvas.example.test'


class ScopedBrowserSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='imperium-scoped-selection-')
        self.broker=Broker(self.tmp.name);self.now=0;self.preview_now=0
        self.scoped=ScopedBrowserSelection(self.broker,ORIGIN,lambda:self.now,lambda:self.preview_now)
    def tearDown(self):self.scoped.close();self.tmp.cleanup()
    def offer(self):self.scoped.issue(True,True);return self.scoped.offer(packet())['id']
    def sources(self):return self.broker.inspect_state()['sources']

    def test_default_disabled_then_explicit_preview_and_independent_storage_confirmation(self):
        self.assertFalse(self.scoped.permission()['available'])
        with self.assertRaises(BrowserSelectionFault):self.scoped.offer(packet())
        identity=self.offer();self.assertEqual(self.sources(),[])
        self.assertEqual(self.scoped.pending()['id'],identity)
        self.assertTrue(self.scoped.confirm(identity,True,True)['eligible'])
        self.assertEqual(len(self.sources()),1);self.assertEqual(self.broker.effects(),[])
        self.scoped.revoke();self.assertEqual(len(self.sources()),1)

    def test_naive_renewal_counterexample_is_refused_even_out_of_band(self):
        for direct in [False,True]:
            identity=self.offer()
            if direct:
                self.scoped.consent.revoke();self.scoped.consent.issue(True,True)
            else:
                self.scoped.revoke();self.scoped.issue(True,True)
            with self.assertRaises(BrowserSelectionFault):self.scoped.confirm(identity,True,True)
            self.assertEqual(self.sources(),[])
            self.assertEqual(self.scoped.pending()['status'],'browser-selection-none')

    def test_consent_expiry_at_confirm_is_independent_of_preview_deadline(self):
        self.scoped.issue(True,True);self.now=self.preview_now=290
        identity=self.scoped.offer(packet())['id']
        self.now=self.preview_now=300
        with self.assertRaises(BrowserSelectionFault):self.scoped.confirm(identity,True,True)
        self.assertEqual(self.sources(),[]);self.assertEqual(self.scoped.snapshot()['phase'],'expired')

    def test_preview_clock_reentrant_revoke_cannot_admit_after_final_permission_check(self):
        identity=self.offer()
        def clock():self.scoped.consent.revoke();return self.preview_now
        self.scoped._inbox._session._clock=clock
        with self.assertRaises(BrowserSelectionFault):self.scoped.confirm(identity,True,True)
        self.assertEqual(self.sources(),[]);self.assertEqual(self.scoped.snapshot()['phase'],'revoked')

    def test_second_preview_clock_cannot_revoke_consent_and_still_admit(self):
        identity=self.offer()
        reads=[]
        def clock():
            reads.append(True)
            if len(reads)==2:
                self.scoped.consent.revoke()
            return self.preview_now
        self.scoped._inbox._session._clock=clock
        with self.assertRaises(BrowserSelectionFault):
            self.scoped.confirm(identity,True,True)
        self.assertEqual(len(reads),2)
        self.assertEqual(self.sources(),[])

    def test_preview_clock_reentrant_renewal_cannot_rebind_old_source(self):
        identity=self.offer()
        def clock():self.scoped.consent.issue(True,True);return self.preview_now
        self.scoped._inbox._session._clock=clock
        with self.assertRaises(BrowserSelectionFault):self.scoped.confirm(identity,True,True)
        self.assertEqual(self.sources(),[])

    def test_id_scoped_late_cancel_preserves_new_preview_and_consent(self):
        old=self.offer();new=self.scoped.offer(packet())['id']
        self.assertEqual(self.scoped.cancel(identity=old)['status'],'browser-selection-stale')
        self.assertEqual(self.scoped.pending()['id'],new)
        self.assertTrue(self.scoped.permission()['available'])
        self.scoped.cancel(identity=new)
        self.assertEqual(self.scoped.pending()['status'],'browser-selection-none')

    def test_confirm_and_thread_revoke_have_one_serialized_commit_order(self):
        identity=self.offer();entered=threading.Event();release=threading.Event()
        attempting=threading.Event();revoked=threading.Event();results=[]
        original=self.scoped._inbox._session.store.admit
        def admit(*args):
            entered.set()
            if not release.wait(2):raise RuntimeError('test release timeout')
            return original(*args)
        def confirm():results.append(self.scoped.confirm(identity,True,True))
        def revoke():attempting.set();self.scoped.revoke();revoked.set()
        with mock.patch.object(self.scoped._inbox._session.store,'admit',side_effect=admit):
            a=threading.Thread(target=confirm);b=threading.Thread(target=revoke)
            a.start();self.assertTrue(entered.wait(2));b.start();self.assertTrue(attempting.wait(2))
            try:self.assertFalse(revoked.wait(.05))
            finally:release.set();a.join(2);b.join(2)
            self.assertFalse(a.is_alive());self.assertFalse(b.is_alive())
        self.assertTrue(results[0]['eligible']);self.assertEqual(len(self.sources()),1)
        self.assertTrue(revoked.is_set());self.assertEqual(self.scoped.snapshot()['phase'],'revoked')

    def test_receiver_duck_composition_uses_same_pending_source_and_current_consent(self):
        native_origin='chrome-extension://'+'a'*32+'/'
        receiver=SelectionReceiver(native_origin,self.scoped)
        try:
            with self.assertRaises(RuntimeFault):SelectionConnection(receiver,native_origin).handle({'type':'selection-hello','version':1})
            self.scoped.issue(True,True);connection=SelectionConnection(receiver,native_origin)
            hello=connection.handle({'type':'selection-hello','version':1})
            receipt=connection.handle({'type':'selection','session':hello['session'],
                'id':'00000000-0000-0000-0000-000000000002','packet':packet()})
            self.assertEqual(self.scoped.pending()['id'],receipt['preview_id'])
            connection.close();self.assertEqual(self.scoped.pending()['id'],receipt['preview_id'])
            self.scoped.revoke()
            with self.assertRaises(BrowserSelectionFault):self.scoped.confirm(receipt['preview_id'],True,True)
            self.assertEqual(self.sources(),[])
        finally:receiver.close()

    def test_reentrant_preview_status_is_redacted_without_recursive_clock(self):
        identity=self.offer();observed=[]
        def clock():observed.append(self.scoped.pending());return self.preview_now
        self.scoped._inbox._session._clock=clock
        self.assertEqual(self.scoped.pending()['id'],identity)
        self.assertEqual(observed,[{'status':'browser-selection-unavailable'}])

    def test_close_is_terminal_and_shared_lock_is_used_by_consent(self):
        self.assertIs(self.scoped._lock,self.scoped.consent._lock)
        identity=self.offer();self.scoped.close();self.scoped.close()
        with self.assertRaises(BrowserReadConsentFault):self.scoped.issue(True,True)
        self.assertFalse(self.scoped.permission()['available'])
        with self.assertRaises(BrowserSelectionFault):self.scoped.confirm(identity,True,True)
        self.assertEqual(self.sources(),[])
