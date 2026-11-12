"""Real HTTP review dispatch with synthetic sources; no model inference."""
import unittest
import uuid

from tests import test_web_chat as helpers

HUMAN = dict(title='Essay',role='assignment-due',qualifier=None,applicability='applicable',
    signup='not-required',time_form='instant',date=None,start=None,end=None,
    earliest='2030-12-03T14:00:00Z',deadline='2030-12-03T18:00:00Z',minutes=60,
    priority=1,state='open',work_key='course:essay')


class ReviewedHTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def admission(self):
        broker=self.server.broker
        broker.grant('review-course','source-fixture')
        quote='Synthetic essay due December 3.'
        broker.register_source('fixture:review',quote.encode(),'v1','review-course')
        s=broker.source_snapshot('fixture:review')
        cite=dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,
                  grant_generation=s.generation,start=0,end=len(s.content),offset_basis='utf8-bytes')
        return dict(cmd='review-admit',review_id=str(uuid.uuid4()),citation=cite,quote=quote,human=dict(HUMAN))

    def test_admit_inspect_read_propose_forget_and_no_implicit_model_or_actions(self):
        payload=self.admission(); identity=payload['review_id']
        self.assertEqual(self.post(payload)[1]['standing'],'human-admitted-planning')
        self.assertTrue(self.post(payload)[1]['idempotent'])
        metadata=self.post({'cmd':'review-inspect','limit':50})[1]
        self.assertEqual(set(metadata['items'][0]),{'id','source_id','forgotten'})
        self.assertNotIn(payload['quote'],str(metadata))
        result=self.post({'cmd':'review-read','ids':[identity]})[1]
        self.assertEqual(result['rows'][0]['quote'],payload['quote'])
        proposal=self.post({'cmd':'review-propose','ids':[identity],
            'now':'2030-12-03T14:00:00Z','until':'2030-12-03T18:00:00Z'})[1]
        self.assertTrue(proposal['feasible_for_selected_reviewed_inputs'])
        self.assertEqual(len(proposal['proposal']['blocks']),1)
        self.post({'cmd':'review-forget','id':identity})
        self.assertEqual(self.post({'cmd':'review-read','ids':[identity]})[1]['rows'],[])
        self.assertEqual(self.post({'cmd':'review-inspect','limit':50})[1]['items'][0]['forgotten'],1)
        self.assertEqual(self.predictor.starts,0)
        self.assertEqual(self.predictor.requests,[])
        self.assertEqual(self.server.companion._history,[])
        self.assertEqual(self.server.broker.effects(),[])

    def test_nested_closed_fields_types_bound_and_session_refusals(self):
        payload=self.admission()
        self.assertEqual(self.post(payload,token='wrong')[0],403)
        self.assertEqual(self.post(dict(payload,host='private.invalid'))[0],400)
        self.assertEqual(self.post(dict(payload,human=[]))[0],400)
        bad=dict(payload,human=dict(HUMAN,extra='not allowed'))
        self.assertEqual(self.post(bad)[1]['reason'],'review-schema')
        self.assertEqual(self.post({'cmd':'review-read','ids':'not-a-list'})[0],400)
        self.assertEqual(self.post({'cmd':'review-inspect','limit':True})[0],400)
        self.assertEqual(self.post({'cmd':'review-inspect','limit':101})[1]['status'],'rejected')
        self.assertEqual(self.post({'cmd':'review-propose','ids':[],
            'now':'2030-12-03T14:00:00Z','until':'2030-12-03T18:00:00Z'})[1]['status'],'rejected')
        self.assertEqual(self.post({'cmd':'review-inspect','limit':50})[1]['items'],[])

    def test_revoked_source_never_returns_derived_quote_and_invalid_time_is_bounded(self):
        payload=self.admission(); identity=payload['review_id']; self.post(payload)
        badtime=self.post({'cmd':'review-propose','ids':[identity],'now':'tomorrow','until':'later'})[1]
        self.assertEqual(badtime['status'],'rejected')
        self.assertTrue(badtime['reason'].startswith('review-'))
        self.post({'cmd':'revoke','id':'review-course'})
        result=self.post({'cmd':'review-read','ids':[identity]})[1]
        self.assertEqual(result['rows'],[])
        self.assertNotIn(payload['quote'],str(result))
