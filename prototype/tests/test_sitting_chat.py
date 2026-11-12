"""Explicit sitting read through real HTTP and the actual client script."""
import base64
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock,patch

from imperium.broker import Rejected
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.reviewed_obligations import ReviewedObligations
from tests import test_upload_web as helpers
from tests.test_chat_start import _DRIVER


BODY='SYNTHETIC: optics exam sitting September 10, 2031 10:00 to 11:00 UTC. This does not authenticate enrollment or signup.'


class SittingChatHTTPTests(unittest.TestCase):
    setUp=helpers.UploadHTTPTests.setUp
    tearDown=helpers.UploadHTTPTests.tearDown
    post=helpers.UploadHTTPTests.post
    raw=helpers.UploadHTTPTests.raw

    def attach(self,body=BODY):
        p=self.post({'cmd':'message-prepare','basename':'synthetic.json'})[1]
        raw=json.dumps(dict(id='synthetic',threadId='synthetic',internalDate='1710000000000',payload=dict(mimeType='text/plain',body=dict(data=base64.urlsafe_b64encode(body.encode()).decode().rstrip('='),size=len(body.encode())))),indent=2)+'\n'
        saved=self.raw(json.dumps(dict(id=p['id'],basename='synthetic.json',chunks=[raw[i:i+1024] for i in range(0,len(raw),1024)],human_selected=True,acknowledged=True)),path='/api/selected-message')[1]
        self.assertTrue(saved['eligible']);return p['id']

    def test_route_is_explicit_bounded_and_never_admits_or_writes_history(self):
        identity=self.attach();self.predictor.complete=Mock(return_value=FixtureCompletion('{"sitting_reported":true}',.1))
        request={'cmd':'message-sitting','id':identity}
        self.assertEqual(self.post(dict(request,path='/not-read'))[0],400)
        status,result=self.post(request)
        self.assertEqual(status,200);self.assertEqual(result['quote'],BODY)
        self.assertIs(result['model_sitting_reported'],True);self.assertIs(result['schedule_eligible'],False)
        self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
        self.assertEqual(self.server.agent._history,[]);self.assertEqual(self.server.companion._history,[])
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])
        self.post({'cmd':'message-forget','id':identity})
        self.assertEqual(self.post(request)[1]['reason'],'attachment-excluded')

    def test_session_clear_during_success_and_error_discards(self):
        for failure in (False,True):
            identity=self.attach()
            def canceled(*args,**kwargs):
                self.server.uploads.cancel()
                if failure:raise RuntimeFault('synthetic-inference-fault')
                return FixtureCompletion('{"sitting_reported":true}',.1)
            self.predictor.complete=Mock(side_effect=canceled)
            with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):self.server.uploads.sitting(identity)

    def test_oversized_part_refuses_before_model_and_no_automatic_start(self):
        identity=self.attach('x'*769);self.predictor.complete=Mock()
        self.assertEqual(self.post({'cmd':'message-sitting','id':identity})[1]['reason'],'selection-whole-part-too-large')
        self.predictor.complete.assert_not_called();self.assertEqual(self.predictor.starts,0)


class SittingChatUITests(unittest.TestCase):
    def test_exact_request_starts_only_local_model_and_keeps_read_authority(self):
        script=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const payload={status:'sitting-evidence-judgment',profile:'single-plain-sitting-judgment-v1',authority:'unverified model judgment about supplied source only',model_sitting_reported:true,schedule_eligible:false,human_role:null,time:null,signup:'unverified',quote:'SYNTHETIC_EXAM_QUOTE',citation:{basis:'gmail-decoded-part-v1'},effects:[]};
 const ask=async(p,q)=>{p.get('chat-text').value=q;await p.run('sendChat({preventDefault(){}})');};
 const configure=p=>{p.run('activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');p.handlers['model-start']=()=>state('ready');p.handlers['message-sitting']=()=>payload;};
 const p=await boot();configure(p);await ask(p,'does this email mention an exam?');
 const negative=await boot();configure(negative);negative.handlers['message-sitting']=()=>({...payload,model_sitting_reported:false});await ask(negative,'does this message report an exam sitting');
 const late=await boot(),held=deferred();configure(late);late.run('modelState="ready"');late.handlers['message-sitting']=()=>held.promise;late.get('chat-text').value='check this email for an exam sitting';const pending=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');held.resolve(payload);await pending;
 const invalid=await boot();configure(invalid);invalid.handlers['message-sitting']=()=>({...payload,signup:'confirmed',quote:'INVALID_SENTINEL'});await ask(invalid,'does this email mention an exam');
 const absent=await boot();await ask(absent,'does this email mention an exam?');
 const preview=await boot();configure(preview);preview.handlers['message-preview']=()=>({});await ask(preview,'show this message');
 process.stdout.write(JSON.stringify({calls:p.calls,text:p.get('chat-transcript').textContent,negative:negative.get('chat-transcript').textContent,late:late.get('chat-transcript').textContent,invalid:invalid.get('chat-transcript').textContent,absent:absent.calls,preview:preview.calls}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});'''
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run(['node','-e',script,str(root/'ui/app.js')],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr);data=json.loads(result.stdout)
        self.assertEqual([x['cmd'] for x in data['calls']],['model-status','model-start','message-sitting'])
        self.assertIn('SYNTHETIC_EXAM_QUOTE',data['text']);self.assertIn('unverified reading',data['text'])
        self.assertIn('does not establish that you have no exams',data['negative'])
        self.assertNotIn('SYNTHETIC_EXAM_QUOTE',data['late']);self.assertNotIn('INVALID_SENTINEL',data['invalid'])
        self.assertEqual([x['cmd'] for x in data['absent']],['model-status'])
        self.assertEqual([x['cmd'] for x in data['preview']],['model-status','message-preview'])


if __name__=='__main__':unittest.main()
