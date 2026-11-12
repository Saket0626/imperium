"""Human-reviewed classes reserve time without being exams or work estimates."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import unittest
from imperium.reviewed_inputs import validate_human, planning_record, ReviewInputFault
from imperium.review_text import parse
from imperium.day_plan import propose_day
from tests import test_reviewed_inputs as fields
from tests import test_selected_candidates as sources
from imperium.review_conversation import ReviewConversation
from imperium.reviewed_obligations import ReviewedObligations

QUOTE='Synthetic class December 10, 2026, 10:00 to 11:00 UTC.'

def event(**changes):
    value=fields.human(title='Synthetic class',role='fixed-event',
        start='2026-12-10T10:00:00Z',end='2026-12-10T11:00:00Z')
    value.update(changes);return value


class FixedEventTests(unittest.TestCase):
    def test_class_reserves_its_interval_and_work_uses_only_remaining_time(self):
        reviewed=validate_human(QUOTE,event())
        self.assertTrue(reviewed['schedule_eligible']);self.assertEqual(reviewed['role'],'fixed-event')
        record=planning_record('class',reviewed)
        self.assertEqual(record['work'],[])
        essay=planning_record('essay',validate_human('Synthetic essay.',fields.work_fields(
            earliest='2026-12-10T09:00:00Z',deadline='2026-12-10T12:00:00Z',minutes=120,state='open')))
        proposal=propose_day(datetime(2026,12,10,9,tzinfo=timezone.utc),datetime(2026,12,10,12,tzinfo=timezone.utc),
                             record['hard'],essay['work'])
        self.assertTrue(proposal['all_placed'])
        fixed=[x for x in proposal['blocks'] if x['kind']=='fixed']
        work=[x for x in proposal['blocks'] if x['kind']=='work']
        self.assertEqual(len(fixed),1);self.assertEqual(len(work),2)
        self.assertEqual(fixed[0]['start'],'2026-12-10T10:00:00Z')
        for block in work:
            self.assertTrue(block['end']<=fixed[0]['start'] or block['start']>=fixed[0]['end'])

    def test_unknown_or_closed_event_does_not_reserve_or_invent_a_work_estimate(self):
        for change,reason in [({'signup':'unknown'},'event-signup-unknown'),
                              ({'state':'complete'},'event-state-not-open'),
                              ({'state':'blocked'},'event-state-not-open'),
                              ({'applicability':'unknown'},'applicability-unknown')]:
            row=validate_human(QUOTE,event(**change))
            self.assertIn(reason,row['ineligible_reasons'])
            self.assertEqual(planning_record('not-ready',row),{'hard':[],'work':[]})
            self.assertNotIn('minutes-unknown',row['ineligible_reasons'])
        for changes in ({'minutes':60},{'end':'2026-12-10T10:00:00Z'},{'earliest':'2026-12-10T09:00:00Z'}):
            with self.assertRaises(ReviewInputFault):validate_human(QUOTE,event(**changes))
        self.assertIn('exam-signup-unknown',validate_human(QUOTE,fields.human(signup='unknown'))['ineligible_reasons'])
        self.assertNotIn('event-signup-unknown',validate_human(QUOTE,fields.human(signup='unknown'))['ineligible_reasons'])

    def test_browser_review_accepts_same_class_and_keeps_unknowns_ineligible(self):
        path=Path(__file__).resolve().parents[1]/'ui'/'reviewed.js'
        script=r'''const fs=require('fs'),vm=require('vm');let code=fs.readFileSync(process.argv[1],'utf8');
code=code.replace(/\}\)\(\);\s*$/,'globalThis.check={humanFault,ineligibleReasons};})();');
const c={document:{querySelector(){return null;}},TextEncoder};vm.createContext(c);vm.runInContext(code,c);
const h=JSON.parse(process.argv[2]);process.stdout.write(JSON.stringify({fault:c.check.humanFault('Synthetic class.',h),
 reasons:c.check.ineligibleReasons(h),unknown:c.check.ineligibleReasons({...h,signup:'unknown'}),
 bad:c.check.humanFault('Synthetic class.',{...h,minutes:60})}));'''
        done=subprocess.run(['node','-e',script,str(path),json.dumps(event())],capture_output=True,text=True,timeout=5)
        self.assertEqual(done.returncode,0,done.stderr);r=json.loads(done.stdout)
        self.assertIsNone(r['fault']);self.assertEqual(r['reasons'],[])
        self.assertEqual(r['unknown'],['event-signup-unknown']);self.assertEqual(r['bad'],'schema')
        for word in ('class','meeting','appointment','fixed event'):
            self.assertEqual(parse(word,'role')['human'],{'role':'fixed-event'})


class FixedEventConversationTests(unittest.TestCase):
    setUp=sources.SelectedCandidateTests.setUp
    candidate=sources.SelectedCandidateTests.candidate
    payload=sources.SelectedCandidateTests.payload
    attach=sources.SelectedCandidateTests.attach

    def test_explicit_class_review_asks_start_end_then_preview_before_saving(self):
        self.runtime.reply=self.payload([self.candidate(title='Synthetic class',role='action-request',time_text='December 10',quote=QUOTE)])
        identity,receipt=self.attach(text=QUOTE)
        batch=self.session.candidates(identity);review=ReviewConversation(self.session)
        current=review.open(identity,batch['batch_id'],0)
        for answer in ['Synthetic class','class','applies','not required','exact time','2026-12-10T10:00:00Z','2026-12-10T11:00:00Z']:
            current=review.message(current['draft_id'],current['version'],answer)
        self.assertEqual(current['status'],'review-preview');self.assertTrue(current['normalized']['schedule_eligible'])
        self.assertNotIn('minutes',current['missing']);self.assertIsNone(current['human']['minutes'])
        store=ReviewedObligations(self.broker);self.assertEqual(store.inspect()['items'],[])
        current=review.message(current['draft_id'],current['version'],'confirm review')
        proposed=store.propose([current['draft_id']],'2026-12-10T09:00:00Z','2026-12-10T12:00:00Z')
        self.assertEqual(proposed['proposal']['blocks'][0]['kind'],'fixed')
        self.assertEqual(proposed['effects'],[])
        self.session.forget(identity)
        self.assertEqual(store.propose([current['draft_id']],'2026-12-10T09:00:00Z','2026-12-10T12:00:00Z')['proposal']['blocks'],[])

    def test_saved_class_context_reports_fixed_window_without_unknown_work(self):
        import uuid
        from imperium.agent_session import AgentSession
        from imperium.local_model import FixtureCompletion
        identity,receipt=self.attach(text=QUOTE)
        source=self.broker.source_snapshot(receipt['source_id'])
        citation=dict(source_id=source.source_id,revision=source.revision,sha256=source.sha256,
                      grant_generation=source.generation,start=0,end=len(source.content),offset_basis='utf8-bytes')
        ReviewedObligations(self.broker).admit(str(uuid.uuid4()),citation,QUOTE,event())
        class Predictor:
            def complete(self,prompt,**kwargs):
                return FixtureCompletion(json.dumps({'tool':'context.reviewed','arguments':{}}),.01)
        agent=AgentSession(self.broker,Predictor(),lambda:datetime(2026,12,10,9,tzinfo=timezone.utc))
        self.addCleanup(agent.close)
        text=agent.answer('What classes do I have?')['reply']
        self.assertIn('Fixed event: 2026-12-10T10:00:00Z to 2026-12-10T11:00:00Z',text)
        self.assertNotIn('Available from: None',text)
        self.assertNotIn('Estimated work: unknown',text)
        self.assertNotIn('Exam window',text)
