"""Independent adversarial decoder regressions from observed failures; synthetic only."""
import base64
import json
import unittest
from imperium.gmail_message import decode_gmail_message


def message(payload=None,**extra):
    value={'id':'review','threadId':'thread','internalDate':'1','payload':payload or {'mimeType':'text/plain','body':{'data':'U2VjcmV0'}}}
    value.update(extra)
    return json.dumps(value).encode()


class GmailDecoderReviewTests(unittest.TestCase):
 def test_bad_utf8_surrogates_and_noncanonical_numbers_never_escape(self):
    for value in [b'\xff',message(snippet='\ud800'),message({'mimeType':'text/plain','headers':[{'name':'Subject','value':'\ud800'}],'body':{'data':'U2VjcmV0'}}),message(internalDate='²'),b'{"id":"x","threadId":"y","extra":'+b'1'*5000+b'}']:
        result=decode_gmail_message(value)
        self.assertIn(result['status'],['gmail-refused','gmail-message'])
        if result['status']=='gmail-message':self.assertEqual(result['coverage'],'partial')
        else:self.assertEqual(result['texts'],[])
    for token in ['NaN','Infinity','-Infinity']:
        raw=b'{"id":"x","threadId":"y","extra":'+token.encode()+b'}'
        self.assertEqual(decode_gmail_message(raw)['status'],'gmail-refused')

 def test_attachment_disposition_and_entire_container_are_withheld(self):
    child={'mimeType':'text/plain','body':{'data':'U2VjcmV0'}}
    cases=[{'mimeType':'multipart/mixed','filename':'attachment.eml','parts':[child]},
           {'mimeType':'multipart/mixed','body':{'attachmentId':'synthetic-id'},'parts':[child]},
           dict(child,headers=[{'name':'Content-Disposition','value':'attachment'}]),
           dict(child,headers=[{'name':'Content-Disposition','value':'X-custom'}]),
           dict(child,headers=[{'name':'Content-Disposition','value':'inline'},{'name':'Content-Disposition','value':'attachment'}])]
    for payload in cases:
        with self.subTest(payload=payload):
            result=decode_gmail_message(message(payload))
            self.assertEqual(result['coverage'],'partial')
            self.assertEqual(result['texts'],[])
            self.assertNotIn('Secret',json.dumps(result))

 def test_invalid_header_budget_limits_work_and_output_notes(self):
    raw=message({'mimeType':'text/plain','headers':[None]*9000,'body':{'data':'QQ'}})
    result=decode_gmail_message(raw)
    self.assertEqual(result['coverage'],'partial')
    self.assertLessEqual(len(result['unparsed']),34)
    self.assertIn('header-bound',[row['reason'] for row in result['unparsed']])
    self.assertLess(len(json.dumps(result)),10000)

 def test_header_overflow_container_cannot_hide_attachment_disposition(self):
    payload={'mimeType':'multipart/mixed','headers':[{'name':'Received','value':'synthetic'}]*32+[{'name':'Content-Disposition','value':'attachment'}], 'parts':[{'mimeType':'text/plain','body':{'data':'U2VjcmV0'}}]}
    result=decode_gmail_message(message(payload))
    self.assertEqual(result['coverage'],'partial')
    self.assertEqual(result['texts'],[])
    self.assertIn('header-bound',[row['reason'] for row in result['unparsed']])
