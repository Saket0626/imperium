"""Adversarial multi-field bundles; acceptance never admits a planning row."""
import copy
import dataclasses
import json
import unittest

from imperium.canvas_review_evidence import build_canvas_review_evidence, validate_canvas_review_evidence
from tests.test_canvas_citation import snapshot
from tests.test_canvas_assignment import resource


class CanvasReviewEvidenceTests(unittest.TestCase):
    def test_complete_bundle_preserves_claims_and_unknowns_without_authority(self):
        source = snapshot()
        result = build_canvas_review_evidence(source)
        self.assertEqual(result['status'], 'canvas-review-evidence')
        evidence = result['evidence']
        self.assertEqual(validate_canvas_review_evidence(source, evidence), result)
        self.assertEqual(len(evidence['fields']), 11)
        self.assertEqual(evidence['fields']['/lock_at'], {'state': 'missing'})
        self.assertEqual(evidence['fields']['/id']['value'], '9007199254740993')
        self.assertIs(evidence['schedule_eligible'], False)
        self.assertIn('human applicability', evidence['authority'])
        # Returned evidence is regenerated: caller mutations cannot alter it.
        checked = validate_canvas_review_evidence(source, evidence)
        evidence['fields']['/name']['value'] = 'changed'
        self.assertNotEqual(checked['evidence'], evidence)

    def test_missing_extra_mixed_and_boolean_equal_fields_refuse(self):
        source = snapshot(resource(published=True))
        good = build_canvas_review_evidence(source)['evidence']
        cases = []
        for section in ('fields', 'citations'):
            value = copy.deepcopy(good); del value[section]['/due_at']; cases.append(value)
            value = copy.deepcopy(good); value[section]['/description'] = {}; cases.append(value)
        value = copy.deepcopy(good); value['fields']['/published']['value'] = 1; cases.append(value)
        value = copy.deepcopy(good); value['citations']['/id']['grant_generation'] = True; cases.append(value)
        value = copy.deepcopy(good); value['fields']['/lock_at'] = {'state':'null','kind':'null','value':None}; cases.append(value)
        value = copy.deepcopy(good); value['citations']['/due_at']['store_epoch'] = 'other'; cases.append(value)
        value = copy.deepcopy(good); value['schedule_eligible'] = 0; cases.append(value)
        value = copy.deepcopy(good); value['authority'] = 'verified student'; cases.append(value)
        value = copy.deepcopy(good); value['quote'] = 'raw JSON'; cases.append(value)
        value = copy.deepcopy(good); value['fields']['/name']['extra'] = []; cases.append(value)
        for value in cases:
            with self.subTest(value=value):
                result = validate_canvas_review_evidence(source, value)
                self.assertEqual(set(result), {'status','reason'})
                self.assertEqual(result['status'], 'refused')

    def test_any_resource_or_grant_change_invalidates_entire_bundle(self):
        source = snapshot()
        good = build_canvas_review_evidence(source)['evidence']
        for newer in (snapshot(resource(description='new omitted content')),
                      snapshot(resource(due_at=None)),
                      dataclasses.replace(source,generation=2),
                      dataclasses.replace(source,store_epoch='restored-store'),
                      dataclasses.replace(source,grant_id='wrong'),
                      dataclasses.replace(source,content=b'{}')):
            self.assertEqual(validate_canvas_review_evidence(newer,good)['status'],'refused')

    def test_no_private_omissions_or_automatic_date_resolution(self):
        source=snapshot(resource(description='PRIVATE HTML',submission={'grade':'PRIVATE GRADE'},
                                 due_at='2031-08-01T12:00:00-00:00',
                                 overrides=[{'due_at':'2032-01-01T00:00:00Z','title':'PRIVATE GROUP'}]))
        result=build_canvas_review_evidence(source)
        self.assertEqual(result['evidence']['fields']['/due_at']['offset_semantics'],'unknown-local-offset')
        self.assertNotIn('PRIVATE',json.dumps(result))
        self.assertFalse(result['evidence']['schedule_eligible'])
        self.assertEqual(build_canvas_review_evidence(object()),{'status':'refused','reason':'source'})


if __name__ == '__main__':
    unittest.main()
