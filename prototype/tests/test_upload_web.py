"""Strict route-specific upload framing in actual synthetic loopback HTTP."""
import http.client
import json
import socket
import unittest
from tests import test_web_chat as helpers
from imperium.web import UPLOAD_BODY_CAP


class UploadHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def raw(self,body,path='/api/selected-text',headers=None):
        port=self.server.bound_port;conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        h={'Content-Type':'application/json','Origin':'http://127.0.0.1:'+str(port),
            'Sec-Fetch-Site':'same-origin','X-Imperium-Session':self.server.token}
        h.update(headers or {})
        try:
            conn.request('POST',path,body,h);r=conn.getresponse();return r.status,json.loads(r.read())
        finally:conn.close()
    def body(self,chunks=None):
        p=self.post({'cmd':'attachment-prepare','basename':'synthetic.txt'})[1]
        return {'id':p['id'],'basename':'synthetic.txt','human_selected':True,
            'acknowledged':True,'chunks':chunks or ['Synthetic selected source. No real personal facts.']}
    def test_new_path_large_escaped_bytes_and_old_limit_remains(self):
        body=self.body(['\x01'*1024]*16)
        raw=json.dumps(body).encode();self.assertGreater(len(raw),8192)
        result=self.raw(raw+b' '*(UPLOAD_BODY_CAP-len(raw)))
        self.assertEqual(result[0],200);self.assertEqual(result[1]['status'],'attachment-stored')
        snapshot=self.server.broker.source_snapshot(result[1]['source_id'])
        self.assertEqual(snapshot.content,b'\x01'*16384)
        self.assertEqual(self.raw(b' '*8193,path='/api')[0],400)
        self.assertEqual(self.raw(b' '*(UPLOAD_BODY_CAP+1))[0],400)
        self.assertEqual(self.predictor.starts,0)
        self.assertEqual(self.server.broker.effects(),[])
    def test_duplicate_depth_bad_utf8_extra_path_and_flags_refused(self):
        valid=self.body();raw=json.dumps(valid)
        bad=[('{"id":"x","id":"y"}',400),('['*9+'0'+']'*9,400),(b'\xff',400),
            (raw[:-1]+',"path":"/private/not-opened"}',400)]
        for payload,status in bad:self.assertEqual(self.raw(payload)[0],status)
        for key,value in [('human_selected',1),('acknowledged',False)]:
            data=dict(valid);data[key]=value
            self.assertEqual(self.raw(json.dumps(data))[1]['status'],'rejected')
        self.assertEqual(self.server.uploads.inspect()['items'],[])
        self.assertEqual(self.server.broker.inspect_state()['grants'],[])
    def test_header_auth_before_body_and_exact_path(self):
        port=self.server.bound_port
        with socket.create_connection(('127.0.0.1',port),timeout=2) as sock:
            sock.sendall(('POST /api/selected-text HTTP/1.1\r\nHost: wrong.invalid\r\n'
                'Content-Length: 131072\r\nContent-Type: application/json\r\n\r\n').encode())
            data=sock.recv(4096)
            self.assertIn(b' 403 ',data)
        self.assertEqual(self.raw('{}',headers={'X-Imperium-Session':'wrong'})[0],403)
        self.assertEqual(self.raw('{}',path='/api/selected-text?extra')[0],404)
        self.assertEqual(self.server.uploads.inspect()['items'],[])
    def test_replay_clear_and_forget_through_actual_routes(self):
        body=self.body();first=self.raw(json.dumps(body))[1]
        self.assertEqual(first['status'],'attachment-stored')
        self.assertTrue(self.raw(json.dumps(body))[1]['idempotent'])
        changed=dict(body);changed['chunks']=['Different synthetic text']
        self.assertEqual(self.raw(json.dumps(changed))[1]['reason'],'attachment-replay-conflict')
        self.assertTrue(self.post({'cmd':'attachment-list'})[1]['items'][0]['eligible'])
        self.post({'cmd':'attachment-forget','id':body['id']})
        self.assertEqual(self.raw(json.dumps(body))[1]['reason'],'attachment-canceled')
        self.assertFalse(self.post({'cmd':'attachment-list'})[1]['items'][0]['eligible'])
        self.assertEqual(self.post({'cmd':'attachment-answer','id':body['id'],'question':'Read'})[1]['reason'],'attachment-excluded')
        other=self.body();self.post({'cmd':'chat-clear'})
        self.assertEqual(self.raw(json.dumps(other))[1]['reason'],'attachment-canceled')
        self.server.uploads.close()
        self.assertEqual(self.post({'cmd':'attachment-prepare','basename':'later.txt'})[1]['reason'],'attachment-closed')

    def test_candidate_route_is_closed_scoped_and_read_only(self):
        from unittest.mock import Mock
        from imperium.local_model import FixtureCompletion
        body=self.body(['Synthetic essay due Friday.'])
        saved=self.raw(json.dumps(body))[1]
        complete=Mock(return_value=FixtureCompletion(json.dumps({'candidates':[{
            'title':'Synthetic essay','role':'assignment-due','time_text':'Friday',
            'quote':'Synthetic essay due Friday.'}]}),.1))
        self.predictor.complete=complete
        invalid=self.post({'cmd':'attachment-candidates','id':body['id'],'grant':True})
        self.assertEqual(invalid[0],400);complete.assert_not_called()
        result=self.post({'cmd':'attachment-candidates','id':body['id']})[1]
        self.assertEqual(result['status'],'candidates-only')
        self.assertEqual(result['attachment']['id'],body['id'])
        self.assertFalse(result['candidates'][0]['schedule_eligible'])
        self.assertEqual(result['complete_source'],'Synthetic essay due Friday.')
        from imperium.reviewed_obligations import ReviewedObligations
        self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
        self.assertEqual(self.server.broker.effects(),[])
        self.post({'cmd':'attachment-forget','id':body['id']});complete.reset_mock()
        self.assertEqual(self.post({'cmd':'attachment-candidates','id':body['id']})[1]['reason'],'attachment-excluded')
        complete.assert_not_called()
