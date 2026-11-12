"""Synthetic local consent only; never grants Chrome, OS or account access."""
import threading
import traceback
import unittest
from imperium.browser_read_consent import BrowserReadConsent, BrowserReadConsentFault

ORIGIN = 'https://canvas.example.test'


class BrowserReadConsentTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.consent = BrowserReadConsent(ORIGIN, lambda:self.now)

    def test_default_disabled_exact_scope_and_explicit_flags(self):
        self.assertFalse(self.consent.allowed(ORIGIN))
        for flags in [(False,True),(True,False),(1,True),(True,1),(None,True),('true',True)]:
            with self.assertRaises(BrowserReadConsentFault):self.consent.issue(*flags)
        granted = self.consent.issue(True,True)
        self.assertEqual(granted,{'origin':ORIGIN,'scope':'selected-browser-text','phase':'active',
            'generation':1,'remaining_seconds':300.0,'authority':'local-consent-only'})
        granted['phase']='closed'
        self.assertTrue(self.consent.allowed(ORIGIN))

    def test_inclusive_300_second_expiry_cannot_revive_without_new_consent(self):
        self.consent.issue(True,True)
        self.now=309.999;self.assertTrue(self.consent.allowed(ORIGIN))
        self.now=310;self.assertFalse(self.consent.allowed(ORIGIN))
        self.assertEqual(self.consent.snapshot()['phase'],'expired')
        self.now=311;self.assertFalse(self.consent.allowed(ORIGIN))
        self.consent.issue(True,True);self.assertTrue(self.consent.allowed(ORIGIN))

    def test_origin_validation_and_other_origin_never_probe_clock(self):
        for origin in [None,'http://canvas.example.test',ORIGIN+'/',ORIGIN+'?private=x',
            'https://u:p@canvas.example.test','https://CANVAS.example.test',ORIGIN+':443']:
            with self.assertRaises(BrowserReadConsentFault):BrowserReadConsent(origin)
        calls=[];consent=BrowserReadConsent(ORIGIN,lambda:calls.append(True) or 0)
        self.assertFalse(consent.allowed('https://other.example.test'));self.assertEqual(calls,[])

    def test_revoke_and_close_are_distinct_and_close_cannot_be_reissued(self):
        self.consent.issue(True,True);self.consent.revoke()
        self.assertFalse(self.consent.allowed(ORIGIN));self.assertEqual(self.consent.snapshot()['phase'],'revoked')
        self.consent.issue(True,True);self.consent.close();snapshot=self.consent.snapshot()
        self.consent.close();self.consent.revoke();self.assertEqual(snapshot,self.consent.snapshot())
        with self.assertRaises(BrowserReadConsentFault):self.consent.issue(True,True)

    def test_invalid_nonfinite_boolean_huge_and_backwards_time_fails_closed(self):
        for invalid in [float('nan'),float('inf'),-1,True,'10',10**1000,9.999]:
            now=[10];consent=BrowserReadConsent(ORIGIN,lambda:now[0]);consent.issue(True,True)
            now[0]=invalid;self.assertFalse(consent.allowed(ORIGIN))
            self.assertEqual(consent.snapshot()['phase'],'clock-refused')
            now[0]=11;self.assertFalse(consent.allowed(ORIGIN))
            consent.issue(True,True);self.assertTrue(consent.allowed(ORIGIN))

    def test_exception_is_opaque_without_private_traceback_context(self):
        def clock():raise RuntimeError('PRIVATE_CLOCK_CANARY')
        consent=BrowserReadConsent(ORIGIN,clock)
        try:consent.issue(True,True)
        except BrowserReadConsentFault as error:
            self.assertIsNone(error.__context__);self.assertIsNone(error.__cause__)
            self.assertNotIn('PRIVATE_CLOCK_CANARY',''.join(traceback.format_exception(type(error),error,error.__traceback__)))
        else:self.fail('expected refusal')

    def test_reentrant_clock_snapshot_and_allowed_are_redacted_without_recursion(self):
        observations=[];consent=None
        def clock():
            observations.append(consent.snapshot());self.assertFalse(consent.allowed(ORIGIN));return 10
        consent=BrowserReadConsent(ORIGIN,clock);consent.issue(True,True)
        self.assertTrue(consent.allowed(ORIGIN))
        self.assertEqual(observations,[{'phase':'checking','authority':'local-consent-only'}]*2)

    def test_reentrant_revoke_or_close_during_clock_cannot_publish_active_grant(self):
        for method in ['revoke','close']:
            consent=None
            def clock():getattr(consent,method)();return 10
            consent=BrowserReadConsent(ORIGIN,clock)
            with self.assertRaises(BrowserReadConsentFault):consent.issue(True,True)
            self.assertFalse(consent.allowed(ORIGIN));self.assertIn(consent.snapshot()['phase'],['revoked','closed'])

    def test_snapshot_clock_revoke_never_returns_stale_active_state(self):
        self.consent.issue(True,True)
        self.consent._clock=lambda:self.consent.revoke() or 10
        self.assertEqual(self.consent.snapshot()['phase'],'revoked')
        self.assertFalse(self.consent.allowed(ORIGIN))

    def test_parallel_issue_revoke_is_serialized_and_final_revoke_wins(self):
        errors=[]
        def worker():
            try:
                for _ in range(20):self.consent.issue(True,True);self.consent.revoke()
            except Exception as error:errors.append(type(error).__name__)
        threads=[threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(2);self.assertFalse(thread.is_alive())
        self.assertEqual(errors,[]);self.consent.revoke()
        self.assertFalse(self.consent.allowed(ORIGIN))
        self.assertEqual(self.consent.snapshot()['generation'],321)
