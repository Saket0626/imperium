"""Selected-source grant and cancellation binding for read-only projections."""
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

from imperium.broker import Rejected
from imperium.calendar_projection import RUNTIME
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tests import test_calendar_admission as admission
from tests.test_calendar_projection import calendar, EVENT, EXCEPTIONS, START, END


def preview(content, start, end, cancel):
    return dict(status="projection-preview",input_hash=hashlib.sha256(content).hexdigest(),
                occurrences=[],omitted=[],evidence=[],window_start=start,window_end=end,schedule_eligible=False)


class ProjectionSessionTests(unittest.TestCase):
    setUp=admission.CalendarAdmissionTests.setUp
    attach=admission.CalendarAdmissionTests.attach

    @unittest.skipUnless(RUNTIME.exists(), "optional reviewed recurrence runtime not provisioned")
    def test_actual_snapshot_projection_is_source_bound_and_not_admitted(self):
        once=EVENT.replace('UID:synthetic-weekly','UID:synthetic-once').replace('RRULE:FREQ=WEEKLY;COUNT=4\n','').replace('EXDATE;TZID=America/Chicago:20261102T090000\n','')
        once=once.replace(';TZID=America/Chicago','').replace('20261026T090000','20261026T090000Z').replace('20261026T100000','20261026T100000Z')
        identity,receipt=self.attach(calendar(EVENT+EXCEPTIONS+'\n'+once).decode())
        old=self.uploads.candidates(identity,"calendar")
        self.uploads.selected_candidate(identity,old['batch_id'],0)
        result=self.uploads.projection(identity,START,END)
        self.assertEqual(len(result['occurrences']),3)
        self.assertEqual(result['source']['source_id'],receipt['source_id'])
        self.assertEqual(result['source']['sha256'],receipt['sha256'])
        self.assertEqual(result['source']['grant_generation'],1)
        self.assertNotIn('batch_id',result)
        self.assertFalse(result['schedule_eligible'])
        self.assertEqual(ReviewedObligations(self.broker).inspect()['items'],[])
        with self.assertRaisesRegex(RuntimeFault,'review-candidate-stale'):
            self.uploads.selected_candidate(identity,old['batch_id'],0)
        self.runtime.complete.assert_not_called();self.assertEqual(self.broker.effects(),[])

    def test_excluded_or_noncalendar_source_never_reaches_projection(self):
        identity,_=self.attach()
        self.uploads.forget(identity,'calendar')
        with patch('imperium.calendar_projection.project_calendar') as project:
            with self.assertRaisesRegex(RuntimeFault,'attachment-excluded'):
                self.uploads.projection(identity,START,END)
            project.assert_not_called()
        item=self.uploads.prepare('synthetic.txt')
        self.uploads.admit(item['id'],'synthetic.txt',['Synthetic text'],True,True)
        with patch('imperium.calendar_projection.project_calendar') as project:
            with self.assertRaisesRegex(RuntimeFault,'attachment-unknown'):
                self.uploads.projection(item['id'],START,END)
            project.assert_not_called()

    def test_clear_forget_and_close_signal_live_job_and_discard_late_result(self):
        for action in ('clear','forget','close'):
            with self.subTest(action=action):
                if action!='clear':
                    # Each subcase gets a fresh session and disposable store.
                    self.setUp()
                identity,_=self.attach()
                entered=threading.Event();release=threading.Event();signals=[]
                def held(content,start,end,cancel):
                    signals.append(cancel);entered.set()
                    if not release.wait(2):raise AssertionError('test deadline')
                    return preview(content,start,end,cancel)
                with patch('imperium.calendar_projection.project_calendar',side_effect=held),ThreadPoolExecutor(max_workers=1) as pool:
                    job=pool.submit(self.uploads.projection,identity,START,END)
                    self.assertTrue(entered.wait(2))
                    if action=='clear':self.uploads.cancel()
                    elif action=='forget':self.uploads.forget(identity,'calendar')
                    else:self.uploads.close()
                    self.assertTrue(signals[0].is_set());release.set()
                    with self.assertRaises((RuntimeFault,Rejected)):job.result(timeout=2)

    def test_new_projection_supersedes_old_even_if_old_computation_ignores_cancel(self):
        identity,_=self.attach();entered=threading.Event();release=threading.Event();seen=[]
        def held(content,start,end,cancel):
            seen.append(cancel)
            if len(seen)==1:
                entered.set()
                if not release.wait(2):raise AssertionError('test deadline')
            return preview(content,start,end,cancel)
        with patch('imperium.calendar_projection.project_calendar',side_effect=held),ThreadPoolExecutor(max_workers=1) as pool:
            old=pool.submit(self.uploads.projection,identity,START,END)
            self.assertTrue(entered.wait(2))
            new=self.uploads.projection(identity,START,END)
            self.assertEqual(new['authority'],'read-only-derived-calendar')
            self.assertTrue(seen[0].is_set());release.set()
            with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):old.result(timeout=2)

    def test_hash_mismatch_never_publishes_as_source_bound_preview(self):
        identity,_=self.attach()
        def wrong(*args):return dict(preview(*args),input_hash='0'*64)
        with patch('imperium.calendar_projection.project_calendar',side_effect=wrong):
            with self.assertRaisesRegex(RuntimeFault,'calendar-projection-output'):
                self.uploads.projection(identity,START,END)
