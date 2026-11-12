"""Independent quote-identity ambiguity, including overlapping UTF8 spans."""
import base64
import hashlib
import json
import unittest
from unittest.mock import Mock
from imperium.broker import SourceSnapshot
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.message_obligations import MessageObligations

class MessageObligationPrimaryTests(unittest.TestCase):
 def test_overlapping_quote_occurrences_are_not_silently_first_matched(self):
    body=b'aaaa'
    content=json.dumps(dict(id='synthetic',threadId='synthetic',internalDate='1710000000000',payload=dict(mimeType='text/plain',body=dict(data=base64.urlsafe_b64encode(body).decode().rstrip('='),size=len(body)))),separators=(',',':')).encode()
    identity='11111111-1111-4111-8111-111111111111'
    snapshot=SourceSnapshot('message:'+identity,content,'selected-gmail-message-v1',hashlib.sha256(content).hexdigest(),'message-upload:'+identity,1,'synthetic-epoch')
    broker=Mock();broker.source_snapshot.return_value=snapshot;runtime=Mock()
    runtime.complete.return_value=FixtureCompletion(json.dumps({'candidates':[dict(title='Synthetic action',role='action-request',time_text=None,quote='aaa',part_path='payload')]}),.1)
    with self.assertRaisesRegex(RuntimeFault,'obligation-quote-ambiguous'):
        MessageObligations(broker,runtime).extract(snapshot.source_id)
