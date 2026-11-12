"""Synthetic pure-decoder profiles, not Canvas account integration tests."""
import hashlib
import json
import unittest
from unittest.mock import patch

from imperium.canvas_assignment import decode_canvas_assignment, INT_MAX


def resource(**changes):
    data = {"id": 9007199254740993, "course_id": "9223372036854775807",
            "name": "Synthetic coastal ecology café report", "due_at": "2031-07-15T11:00:00-05:00",
            "unlock_at": None, "published": True, "locked_for_user": True}
    data.update(changes)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


class CanvasAssignmentTests(unittest.TestCase):
    def test_exact_large_ids_null_missing_dates_and_flags_are_claims(self):
        content = resource()
        result = decode_canvas_assignment(content)
        self.assertEqual(result['status'], 'canvas-assignment-snapshot')
        self.assertEqual(result['resource_sha256'], hashlib.sha256(content).hexdigest())
        self.assertEqual(result['assignment']['id'], '9007199254740993')
        self.assertEqual(result['assignment']['course_id'], str(INT_MAX))
        self.assertEqual(result['fields']['/id']['kind'], 'integer')
        self.assertEqual(result['fields']['/course_id']['kind'], 'string')
        self.assertEqual(result['fields']['/due_at']['value'], '2031-07-15T11:00:00-05:00')
        self.assertEqual(result['fields']['/unlock_at']['state'], 'null')
        self.assertEqual(result['fields']['/lock_at'], {'state': 'missing'})
        self.assertEqual(result['fields']['/published']['value'], True)
        self.assertEqual(result['fields']['/locked_for_user']['value'], True)
        self.assertIn('date-applicability', result['unresolved'])
        self.assertIn('requester-identity', result['unresolved'])
        self.assertFalse(result['schedule_eligible'])
        self.assertNotIn('deadline', result)
        self.assertNotIn('normalized_instant', json.dumps(result))

    def test_private_html_urls_student_lists_and_overrides_never_escape(self):
        content = resource(description='<img src="https://private.test/secret">PRIVATE-HTML',
            assignment_visibility=[111, 222], submission={'grade':'PRIVATE-GRADE'},
            external_tool_tag_attributes={'url':'https://private.test/secret'},
            all_dates=[{'due_at':'2031-01-01T00:00:00Z'}, {'due_at':'2031-12-31T00:00:00Z'}],
            overrides=[{'student_ids':[333], 'due_at':'2032-01-01T00:00:00Z'}],
            has_submitted_submissions=True, **{'PRIVATE-KEY':'PRIVATE-VALUE'})
        result = decode_canvas_assignment(content)
        self.assertEqual(result['status'], 'canvas-assignment-snapshot')
        rendered = json.dumps(result)
        for secret in ['PRIVATE-HTML','PRIVATE-GRADE','private.test','PRIVATE-KEY','PRIVATE-VALUE','2032-01-01','2031-12-31','333']:
            self.assertNotIn(secret, rendered)
        self.assertEqual(result['unknown_field_count'], 1)
        self.assertIn({'field':'all_dates','reason':'date-variants-unresolved','state':'present-unread'},result['omitted'])
        self.assertEqual(result['fields']['/due_at']['value'], '2031-07-15T11:00:00-05:00')
        self.assertIn('submission', result['unresolved'])

    def test_identity_strings_do_not_lose_precision_or_accept_boolean_float_aliases(self):
        for value in [True, False, 1.0, 0, -1, INT_MAX+1, '01', '+1', '1.0', 'self', str(INT_MAX+1), '']:
            with self.subTest(value=value):
                self.assertEqual(decode_canvas_assignment(resource(id=value))['status'], 'refused')
        self.assertEqual(decode_canvas_assignment(resource(id=str(INT_MAX)))['assignment']['id'],str(INT_MAX))

    def test_timestamp_profile_preserves_offsets_and_refuses_normalization_traps(self):
        for value in ['2032-02-29T23:59:59.123456Z','2031-07-15T11:00:00+05:30','2031-07-15T11:00:00-00:00']:
            result=decode_canvas_assignment(resource(due_at=value))
            self.assertEqual(result['fields']['/due_at']['value'], value)
            self.assertEqual(result['fields']['/due_at']['offset_semantics'],
                             'unknown-local-offset' if value.endswith('-00:00') else 'explicit-offset-claim')
        for value in ['2031-02-29T00:00:00Z','2031-07-15','2031-07-15T11:00:00',
                      '2031-07-15T24:00:00Z','2031-07-15T11:00:60Z',
                      '2031-07-15T11:00:00+24:00','2031-07-15T11:00:00+00:60',
                      '2031-07-15T11:00:00.1234567Z', '2031-07-15t11:00:00z',1]:
            with self.subTest(value=value):
                self.assertEqual(decode_canvas_assignment(resource(due_at=value))['status'],'refused')

    def test_optional_boolean_null_missing_and_typed_flags(self):
        self.assertEqual(decode_canvas_assignment(resource(published=None))['fields']['/published']['state'],'null')
        for value in ['true',1,0,[],{}]:
            self.assertEqual(decode_canvas_assignment(resource(published=value))['status'],'refused')
        for name in ['id','course_id','name']:
            self.assertEqual(decode_canvas_assignment(resource(**{name:None}))['status'],'refused')
        missing=json.loads(resource());del missing['course_id']
        self.assertEqual(decode_canvas_assignment(json.dumps(missing).encode())['status'],'refused')

    def test_resource_bounds_duplicate_keys_nonfinite_and_structure(self):
        with patch('imperium.canvas_assignment.hashlib.sha256',side_effect=AssertionError('hash before bound')):
            self.assertEqual(decode_canvas_assignment(b'X'*65537)['reason'],'input-bounds')
        for content in [b'',b'[]',b'null',b'not JSON',b'{"id":1,"id":2}',
                        resource()+b' garbage',b'{"id":1,"course_id":2,"name":"\\ud800"}',
                        resource(name='a\x00b'),resource(name='x'*257),
                        b'{"id":1,"course_id":2,"name":"x","unknown":NaN}',
                        b'{"id":1,"course_id":2,"name":"x","unknown":1e309}',
                        b'{"id":1,"course_id":2,"name":"x","nested":'+b'['*17+b'0'+b']'*17+b'}',
                        resource(unknown=list(range(257))),resource(unknown={'x':list(range(256))} | {str(i):list(range(256)) for i in range(17)})]:
            with self.subTest(content=repr(content)[:70]):
                result=decode_canvas_assignment(content)
                self.assertEqual(set(result),{'status','reason','resource_sha256','resource_bytes'})
                self.assertEqual(result['status'],'refused')
        self.assertEqual(decode_canvas_assignment('not bytes')['reason'],'input')

    def test_whitespace_and_ignored_string_brackets_do_not_change_field_values(self):
        source=b' \n'+resource(description='Escaped "quotes" and [ { } ] are data.\\')+b'\r\n'
        result=decode_canvas_assignment(source)
        self.assertEqual(result['status'],'canvas-assignment-snapshot')
        self.assertEqual(result['resource_sha256'],hashlib.sha256(source).hexdigest())


if __name__ == '__main__':
    unittest.main()
