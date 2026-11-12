"""Typed Canvas reviews through real local HTTP; explicit human decisions only."""
from datetime import datetime
import unittest

from imperium.reviewed_obligations import ReviewedObligations
from tests import test_selected_canvas as helpers


class CanvasReviewChatTests(unittest.TestCase):
    setUp=helpers.CanvasHTTPTests.setUp
    tearDown=helpers.CanvasHTTPTests.tearDown
    post=helpers.CanvasHTTPTests.post
    raw=helpers.CanvasHTTPTests.raw
    attach=helpers.CanvasHTTPTests.attach

    def opened(self):
        self.prepared,_,_=self.attach()
        status,self.current=self.post({'cmd':'canvas-review-open','attachment_id':self.prepared['id']})
        self.assertEqual(status,200)
        return self.current

    def say(self,text):
        status,result=self.post(dict(cmd='plan-review-message',draft_id=self.current['draft_id'],
                                     version=self.current['version'],text=text))
        if result.get('status') in ('review-drafting','review-preview','review-admitted'):self.current=result
        return status,result

    def test_open_unknown_confirm_persist_without_model_or_effect(self):
        opened=self.opened()
        self.assertEqual(opened['status'],'review-drafting')
        self.assertIsNone(opened['human']['title']);self.assertIsNone(opened['human']['deadline'])
        self.assertEqual(len(opened['canvas']['fields']),11)
        self.assertEqual(self.say('confirm review')[1]['reason'],'review-text-phrase')
        self.say('use suggested title and role');self.say('keep unresolved')
        store=ReviewedObligations(self.server.broker)
        self.assertEqual(store.inspect()['items'],[])
        self.assertEqual(self.current['status'],'review-preview')
        saved=self.say('confirm review')[1]
        self.assertTrue(saved['written']);self.assertFalse(saved['receipt']['schedule_eligible'])
        self.assertTrue(self.say('confirm review')[1]['receipt']['idempotent'])
        self.assertEqual(len(store.inspect()['items']),1)
        row=store.read([saved['receipt']['id']])['rows'][0]
        self.assertEqual(row['human']['applicability'],'unknown')
        self.assertEqual(row['canvas']['evidence'],saved['canvas'])
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])

    def test_explicit_human_timing_review_and_forget_excludes_proposal(self):
        self.opened()
        answers=['use suggested title and role','applies','not required','instant',
                 '2031-07-15T10:00:00-05:00','2031-07-15T11:00:00-05:00','30']
        for answer in answers:self.assertEqual(self.say(answer)[0],200)
        self.assertTrue(self.current['normalized']['schedule_eligible'])
        saved=self.say('confirm review')[1];identifier=saved['receipt']['id']
        store=ReviewedObligations(self.server.broker)
        proposal=store.propose([identifier],'2031-07-15T10:00:00-05:00','2031-07-15T11:00:00-05:00')
        self.assertTrue(proposal['feasible_for_selected_reviewed_inputs'])
        self.post({'cmd':'canvas-forget','id':self.prepared['id']})
        self.assertEqual(store.read([identifier])['rows'],[])
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])

    def test_saved_canvas_review_estimate_uses_exact_resource_digest(self):
        self.server.agent.clock = lambda: datetime.fromisoformat('2031-07-15T14:00:00+00:00')
        self.opened()
        for answer in ('use suggested title and role', 'applies', 'not required', 'instant',
                       '2031-07-15T10:00:00-05:00', '2031-07-15T11:00:00-05:00', '30'):
            self.assertEqual(self.say(answer)[0], 200)
        saved = self.say('confirm review')[1]
        citation = saved['citation']
        request = dict(id=saved['receipt']['id'], expected_minutes=30, minutes=45,
                       source_sha256=citation['resource_sha256'], generation=citation['grant_generation'])
        for scope in ({'cmd': 'reviewed-day-work-estimate'},
                      {'cmd': 'reviewed-plan-on-date-work-estimate', 'day': '2031-07-15', 'zone': 'America/Chicago'}):
            status, result = self.post(dict(request, **scope))
            self.assertEqual((status, result['status']), (200, 'answered'))
            estimate = result['data']['proposal']['work_estimate']
            self.assertEqual((estimate['previous_placed'], estimate['proposed_placed']), (30, 45))
            self.assertEqual(result['effects'], [])
            _, wrong = self.post(dict(dict(request, **scope), source_sha256=citation['field_sha256']))
            self.assertNotEqual(wrong['status'], 'answered')
        rows = ReviewedObligations(self.server.broker).read([request['id']])['rows']
        self.assertEqual(rows[0]['normalized']['minutes'], 30)
        self.assertEqual(self.predictor.starts, 0)

    def test_cancel_new_preview_and_session_clear_invalidate_draft(self):
        for mutation in ('cancel','preview','session'):
            with self.subTest(mutation=mutation):
                self.opened();self.say('use suggested title and role');self.say('keep unresolved')
                if mutation=='cancel':self.server.review_conversation.cancel()
                elif mutation=='preview':self.post({'cmd':'canvas-preview','id':self.prepared['id']})
                else:self.server.uploads.cancel()
                result=self.say('confirm review')[1]
                self.assertNotEqual(result.get('status'),'review-admitted')
                self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])

    def test_closed_http_fields_source_type_and_role_do_not_write(self):
        self.opened()
        self.assertEqual(self.post({'cmd':'canvas-review-open','attachment_id':self.prepared['id'],'path':'/not-read'})[0],400)
        self.assertEqual(self.post({'cmd':'canvas-review-open','attachment_id':'not-an-id'})[1]['status'],'rejected')
        # A failed new selection clears the prior candidate cache fail-closed.
        self.assertEqual(self.say('Report title')[1]['reason'],'review-candidate-stale')
        self.opened()
        self.say('Report title')
        self.assertEqual(self.say('exam')[1]['reason'],'review-canvas-assignment-role')
        self.assertIsNone(self.current['human']['role'])
        self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
        self.assertEqual(self.predictor.starts,0)


if __name__=='__main__':unittest.main()
