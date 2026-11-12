"""Independent bounded-work guard before hashing/decoding supplied resource."""
import hashlib
import unittest
from unittest import mock
from imperium.broker import SourceSnapshot
from imperium.gmail_citation import validate_gmail_citation

class GmailCitationPrimaryTests(unittest.TestCase):
 def test_resource_size_is_checked_before_hash_or_decode(self):
    content=b'x'*65537
    identity='11111111-1111-4111-8111-111111111111'
    snapshot=SourceSnapshot('message:'+identity,content,'selected-gmail-message-v1',hashlib.sha256(content).hexdigest(),'message-upload:'+identity,1,'synthetic-epoch')
    with mock.patch('imperium.gmail_citation.hashlib.sha256',side_effect=AssertionError('unbounded hash')),mock.patch('imperium.gmail_citation.decode_gmail_message',side_effect=AssertionError('unbounded decode')):
        result=validate_gmail_citation(snapshot,{},'x')
    self.assertEqual(result,dict(status='gmail-citation-refused',reason='bounds',quote=None,part=None))
