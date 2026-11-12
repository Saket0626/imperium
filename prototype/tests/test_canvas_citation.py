"""Source/field/profile evidence only; no live grant or account assertions."""
import dataclasses
import hashlib
import json
import unittest
from unittest.mock import patch

from imperium.broker import SourceSnapshot
from imperium.canvas_citation import canvas_field_evidence, validate_canvas_citation, REVISION
from tests import test_canvas_assignment as fixtures


def snapshot(content=None, **changes):
    raw = fixtures.resource() if content is None else content
    identity = '11111111-1111-4111-8111-111111111111'
    values = dict(source_id='canvas:'+identity, content=raw, revision=REVISION,
                  sha256=hashlib.sha256(raw).hexdigest(), grant_id='canvas-upload:'+identity,
                  generation=1, store_epoch='synthetic-epoch')
    values.update(changes)
    return SourceSnapshot(**values)


class CanvasCitationTests(unittest.TestCase):
    def test_exact_field_keeps_large_id_type_and_unicode_without_authority(self):
        source = snapshot()
        for pointer in ['/id','/course_id','/name','/due_at']:
            evidence = canvas_field_evidence(source,pointer)
            self.assertEqual(evidence['status'],'canvas-field-evidence')
            self.assertEqual(validate_canvas_citation(source,evidence['citation']),evidence)
            self.assertEqual(set(evidence),{'status','field','citation','authority'})
            self.assertIn('not established',evidence['authority'])
        self.assertEqual(canvas_field_evidence(source,'/id')['field'],
                         {'state':'value','kind':'integer','value':'9007199254740993'})
        self.assertIn('café',canvas_field_evidence(source,'/name')['field']['value'])

    def test_missing_null_timestamp_and_id_representation_are_distinct(self):
        source=snapshot()
        missing=canvas_field_evidence(source,'/lock_at')
        null=canvas_field_evidence(snapshot(fixtures.resource(lock_at=None)),'/lock_at')
        timestamp=canvas_field_evidence(snapshot(fixtures.resource(lock_at='2031-08-01T00:00:00Z')),'/lock_at')
        self.assertEqual(missing['field'],{'state':'missing'})
        self.assertEqual(null['field'],{'state':'null','kind':'null','value':None})
        self.assertEqual(len({x['citation']['field_sha256'] for x in [missing,null,timestamp]}),3)
        integer=canvas_field_evidence(snapshot(fixtures.resource(id=7)),'/id')
        string=canvas_field_evidence(snapshot(fixtures.resource(id='7')),'/id')
        self.assertNotEqual(integer['citation']['field_sha256'],string['citation']['field_sha256'])

    def test_closed_citation_rejects_tamper_profile_epoch_and_bool_generation(self):
        source=snapshot();citation=canvas_field_evidence(source,'/due_at')['citation']
        for changes in [{'grant_generation':True},{'grant_generation':2},{'store_epoch':'changed'},
                        {'source_id':source.source_id+'x'},{'revision':'selected-text-v1'},
                        {'profile':'other'},{'basis':'utf8-bytes'},{'resource_sha256':'0'*64},
                        {'pointer':'/description'},{'pointer':'/due_at/../name'},
                        {'pointer':'/__proto__'},{'field_sha256':'0'*64},{'extra':True}]:
            with self.subTest(changes=changes):
                result=validate_canvas_citation(source,dict(citation,**changes))
                self.assertEqual(set(result),{'status','reason'})
                self.assertEqual(result['status'],'refused')

    def test_replaced_bytes_and_source_context_cannot_replay_old_field(self):
        source=snapshot();citation=canvas_field_evidence(source,'/name')['citation']
        changed=fixtures.resource(name='Different title')
        for newer in [dataclasses.replace(source,content=changed),snapshot(changed),
                      dataclasses.replace(source,generation=2),dataclasses.replace(source,store_epoch='new-epoch'),
                      dataclasses.replace(source,grant_id='other'),dataclasses.replace(source,revision='other')]:
            self.assertEqual(validate_canvas_citation(newer,citation)['status'],'refused')
        malformed=snapshot(b'{"id":1,"course_id":2,"name":"PRIVATE","name":"OTHER"}')
        result=canvas_field_evidence(malformed,'/name')
        self.assertEqual(result,{'status':'refused','reason':'resource'})
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_bound_precedes_hash_and_decode_and_wrong_class_refuses(self):
        source=snapshot(content=b'X'*65537)
        with patch('imperium.canvas_citation.hashlib.sha256',side_effect=AssertionError('too early')), patch('imperium.canvas_citation.decode_canvas_assignment',side_effect=AssertionError('too early')):
            self.assertEqual(canvas_field_evidence(source,'/name'),{'status':'refused','reason':'bounds'})
        self.assertEqual(canvas_field_evidence({'content':b'{}'},'/name')['reason'],'snapshot')


if __name__ == '__main__':
    unittest.main()
