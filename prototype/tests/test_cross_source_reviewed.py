"""Declared synthetic relation cases, not automatic extraction or final acceptance."""
import base64
import json
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import Mock

from imperium.broker import Broker
from imperium.canvas_review_evidence import build_canvas_review_evidence
from imperium.gmail_message import decode_gmail_message
from imperium.reviewed_obligations import ReviewedObligations
from imperium.selected_uploads import SelectedUploads


class CrossSourceReviewedTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.broker=Broker(self.temp.name);self.store=ReviewedObligations(self.broker)
        self.ids=[];self.sources={}

    def human(self,role,**changes):
        values=dict(title='SYNTHETIC linked course work',role=role,qualifier=None,applicability='applicable',
            signup='not-required',time_form='instant',date=None,start=None,end=None,
            earliest='2031-08-01T10:00:00Z',deadline='2031-08-03T18:00:00Z',
            minutes=30,priority=1,state='open',work_key='synthetic-bio-exam')
        if role=='exam-sitting':values.update(start='2031-08-02T14:00:00Z',end='2031-08-02T15:00:00Z',earliest=None,deadline=None,minutes=None)
        values.update(changes);return values

    def add(self,kind,quote,human):
        identity=str(uuid.uuid4());review=str(uuid.uuid4())
        if kind=='canvas':
            raw=json.dumps(dict(id=7,course_id=9,name=quote,due_at='2031-08-03T18:00:00Z'))
        elif kind=='message':
            body=quote.encode();raw=json.dumps(dict(id='synthetic',threadId='synthetic',internalDate='1710000000000',payload=dict(mimeType='text/plain',body=dict(data=base64.urlsafe_b64encode(body).decode().rstrip('='),size=len(body)))))
        else:raw=quote
        upload=SelectedUploads(self.broker,kind)
        receipt=upload.admit(identity,'synthetic.json' if kind!='text' else 'synthetic-syllabus.txt',[raw],True,True)
        source=self.broker.source_snapshot(receipt['source_id'])
        if kind=='canvas':self.store.admit_canvas(review,build_canvas_review_evidence(source)['evidence'],human)
        else:
            if kind=='message':
                part=decode_gmail_message(source.content)['texts'][0]
                citation=dict(basis='gmail-decoded-part-v1',source_id=source.source_id,revision=source.revision,
                    grant_generation=source.generation,store_epoch=source.store_epoch,resource_sha256=source.sha256,
                    part_path=part['path'],decoded_sha256=part['decoded_sha256'],quote_start=0,
                    quote_end=len(quote.encode()),offset_basis='decoded-utf8-bytes')
            else:citation=dict(source_id=source.source_id,revision=source.revision,sha256=source.sha256,
                grant_generation=source.generation,start=0,end=len(quote.encode()),offset_basis='utf8-bytes')
            self.store.admit(review,citation,quote,human)
        self.ids.append(review);self.sources[review]=(upload,identity);return review

    def test_canvas_due_syllabus_and_email_sittings_registration_keep_distinct_roles(self):
        assignment=self.add('canvas','SYNTHETIC course exam upload',self.human('assignment-due'))
        sitting1=self.add('text','SYNTHETIC syllabus: exam August 2, 2031 14:00 to 15:00 UTC.',self.human('exam-sitting'))
        sitting2=self.add('message','SYNTHETIC email: exam August 4, 2031 14:00 to 15:00 UTC.',self.human('exam-sitting',start='2031-08-04T14:00:00Z',end='2031-08-04T15:00:00Z'))
        registration=self.add('message','SYNTHETIC registration closes August 1, 2031 17:00 UTC. This does not confirm signup.',self.human('registration-deadline',deadline='2031-08-01T17:00:00Z',minutes=10))
        result=self.store.propose(self.ids,'2031-08-01T10:00:00Z','2031-08-02T20:00:00Z')
        self.assertEqual(result['conflicts'],[{'ids':[sitting1,sitting2],'reason':'different-human-times'}])
        self.assertEqual({x['id'] for x in result['proposal']['blocks']},{assignment,registration})
        self.assertEqual(len(result['relations'][0]['members']),4)
        self.assertFalse(result['feasible_for_selected_reviewed_inputs'])
        self.assertEqual(len(result['rows']),4);self.assertEqual(result['effects'],[])

    def test_pending_exam_does_not_inherit_registration_or_assignment_eligibility(self):
        sitting=self.add('text','SYNTHETIC exam requires registration.',self.human('exam-sitting',signup='pending'))
        registration=self.add('message','SYNTHETIC register by August 1, 2031 17:00 UTC.',self.human('registration-deadline',deadline='2031-08-01T17:00:00Z',minutes=10))
        result=self.store.planning_inputs(self.ids)
        self.assertEqual(result['hard'],[]);self.assertEqual([x['id'] for x in result['work']],[registration])
        self.assertIn('signup-pending',next(r for r in result['rows'] if r['id']==sitting)['normalized']['ineligible_reasons'])
        self.assertEqual(result['conflicts'],[]);self.assertEqual(len(result['relations']),1)

    def test_different_date_only_claims_are_visible_but_neither_is_selected(self):
        for date in ['2031-08-02','2031-08-04']:
            self.add('text','SYNTHETIC date '+date,self.human('assignment-due',time_form='date',date=date,earliest=None,deadline=None))
        result=self.store.planning_inputs(self.ids)
        self.assertEqual(result['conflicts'][0]['reason'],'different-human-dates')
        self.assertEqual(result['work'],[]);self.assertEqual(len(result['rows']),2)

    def test_identical_labels_without_human_relation_do_not_establish_identity(self):
        for kind in ['text','message']:
            self.add(kind,'SYNTHETIC repeated label',self.human('assignment-due',work_key=None))
        result=self.store.planning_inputs(self.ids)
        self.assertEqual(result['relations'],[]);self.assertEqual(result['conflicts'],[])
        self.assertEqual(len(result['work']),2) # No semantic deduplication claimed.

    def test_revoked_conflicting_source_is_excluded_without_changing_other_claims(self):
        first=self.add('text','SYNTHETIC original exam.',self.human('exam-sitting'))
        second=self.add('message','SYNTHETIC later email.',self.human('exam-sitting',start='2031-08-02T16:00:00Z',end='2031-08-02T17:00:00Z'))
        self.assertEqual(len(self.store.planning_inputs(self.ids)['conflicts']),1)
        upload,identity=self.sources[second];upload.forget(identity)
        result=self.store.propose(self.ids,'2031-08-01T10:00:00Z','2031-08-02T20:00:00Z')
        self.assertEqual(result['conflicts'],[]);self.assertEqual(result['relations'],[])
        self.assertEqual([x['id'] for x in result['rows']],[first]);self.assertEqual(result['omitted'][0]['id'],second)
        self.assertFalse(result['feasible_for_selected_reviewed_inputs']);self.assertEqual(self.broker.effects(),[])

    def test_direct_chat_plan_names_each_conflicting_role_without_model_selection(self):
        from imperium.agent_session import AgentSession
        self.add('text','SYNTHETIC syllabus exam.',self.human('exam-sitting',title='Syllabus exam'))
        self.add('message','SYNTHETIC email exam.',self.human('exam-sitting',title='Email exam',start='2031-08-02T16:00:00Z',end='2031-08-02T17:00:00Z'))
        self.add('message','SYNTHETIC registration deadline.',self.human('registration-deadline',title='Email registration',deadline='2031-08-01T17:00:00Z',minutes=10))
        runtime=Mock();agent=AgentSession(self.broker,runtime,clock=lambda:datetime(2031,8,1,10,tzinfo=timezone.utc))
        result=agent.reviewed_plan()
        self.assertIn('Needs source review (different-human-times)',result['reply'])
        self.assertIn('Syllabus exam [exam-sitting]',result['reply'])
        self.assertIn('Email exam [exam-sitting]',result['reply'])
        self.assertIn('Email registration [registration-deadline]',result['reply'])
        self.assertIn('Neither related claim was selected automatically',result['reply'])
        self.assertIn('Roles and signup states remain separate',result['reply'])
        runtime.complete.assert_not_called();self.assertEqual(agent._history,[])


if __name__=='__main__':unittest.main()
