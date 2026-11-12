"""HTTP + actual client-script selected-email natural question integration."""
import json
from unittest.mock import Mock
import unittest
from tests import test_sitting_chat as sitting
BODY=sitting.BODY
from tests import test_chat_routing_primary as routing
from imperium.local_model import FixtureCompletion
from imperium.reviewed_obligations import ReviewedObligations

class MessageTurnHTTPTests(unittest.TestCase):
    setUp=sitting.SittingChatHTTPTests.setUp
    tearDown=sitting.SittingChatHTTPTests.tearDown
    post=sitting.SittingChatHTTPTests.post
    raw=sitting.SittingChatHTTPTests.raw
    attach=sitting.SittingChatHTTPTests.attach

    def select(self, name, reply='{"evidence_id":"u0"}'):
        replies=[FixtureCompletion(json.dumps({'intent':name,'args':{}}),.1),FixtureCompletion(reply,.1)]
        self.predictor.complete=Mock(side_effect=replies)

    def test_arbitrary_question_uses_bound_source_and_returns_whole_citation_no_admission(self):
        identity=self.attach();self.select('message.answer')
        request={'cmd':'message-turn','id':identity,'text':'What details does this notice give about the sitting?'}
        self.assertEqual(self.post(dict(request,path='/private'))[0],400)
        status,result=self.post(request)
        self.assertEqual(status,200);self.assertEqual(result['quote'],BODY)
        self.assertEqual(result['turn']['intent'],'message.answer')
        self.assertEqual(result['citation']['source_id'],result['attachment']['source_id'])
        self.assertEqual(self.predictor.complete.call_count,2)
        self.assertEqual(self.predictor.complete.call_args_list[0].kwargs,{'max_tokens':128})
        self.assertEqual(self.predictor.complete.call_args_list[1].kwargs,{'max_tokens':64})
        self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
        self.assertEqual(self.server.agent._history,[]);self.assertEqual(self.server.companion._history,[])
        self.assertEqual(self.server.broker.effects(),[]);self.assertEqual(self.predictor.starts,0)

    def test_null_retains_complete_body_and_never_claims_absence(self):
        identity=self.attach();self.select('message.answer','{"evidence_id":null}')
        result=self.post({'cmd':'message-turn','id':identity,'text':'Is the date known?'})[1]
        self.assertEqual(result['status'],'insufficient-evidence');self.assertIsNone(result['quote'])
        self.assertEqual(result['body_evidence'][0]['text'],BODY)
        self.assertIn('not proof',result['negative_scope'])

    def test_selector_failure_unsupported_and_unwired_do_not_dispatch_or_mislabel(self):
        identity=self.attach()
        for name,status in [('none','turn-none'),('message.registration','turn-unrouted'),('profile.read','turn-unrouted')]:
            self.select(name)
            result=self.post({'cmd':'message-turn','id':identity,'text':'Send a reply or carry out an action.'})[1]
            self.assertEqual(result['status'],status);self.assertEqual(self.predictor.complete.call_count,1)
            self.assertEqual(self.server.broker.effects(),[])
        self.predictor.complete=Mock(return_value=FixtureCompletion('{"intent":"calendar.project","args":{}}',.1))
        result=self.post({'cmd':'message-turn','id':identity,'text':'question'})[1]
        self.assertEqual(result['reason'],'selector-intent-ineligible');self.assertNotEqual(result.get('adapter'),'synthetic-only')

    def test_refused_or_oversized_question_never_reaches_selector(self):
        identity=self.attach();self.predictor.complete=Mock()
        for text in ('x'*513,'\ud800','  ','x\x00y'):
            response=self.post({'cmd':'message-turn','id':identity,'text':text})[1]
            self.assertIn(response['status'],('rejected','refused'))
        self.predictor.complete.assert_not_called()
        self.post({'cmd':'message-forget','id':identity})
        self.assertEqual(self.post({'cmd':'message-turn','id':identity,'text':'when?'})[1]['reason'],'attachment-excluded')
        self.predictor.complete.assert_not_called()

class MessageTurnUITests(unittest.TestCase):
    run_script=routing.RoutingBoundaryTests.run_script
    def test_natural_question_readiness_null_and_unsupported_are_honest(self):
        data=self.run_script(r'''
 const payload={status:'insufficient-evidence',profile:'gmail-whole-part-answer-v1',authority:'unverified model-selected source passage',schedule_eligible:false,human_role:null,time:null,signup:'unverified',effects:[],quote:null,citation:null,body_evidence:[{part_path:'payload',text:'UNKNOWN_DATE_COMPLETE_BODY'}],turn:{intent:'message.answer'}};
 const ask=async(p,q)=>{p.get('chat-text').value=q;await p.run('sendChat({preventDefault(){}})');};
 const setup=p=>p.run('activeAttachment={id:"source",filename:"fixture.json",kind:"message"}');
 const p=await boot();setup(p);p.handlers['model-start']=()=>state('ready');p.handlers['message-turn']=()=>payload;await ask(p,'What day will it be?');
 const no=await boot();setup(no);no.run('modelState="ready"');no.handlers['message-turn']=()=>({status:'turn-none',intent:null,effects:[]});await ask(no,'Send a reply');
 const notready=[];for(const state of ['loading','error']){const x=await boot();setup(x);x.run('modelState='+JSON.stringify(state));await ask(x,'What room is the test in?');notready.push(x.calls.map(c=>c.cmd));}
 process.stdout.write(JSON.stringify({calls:p.calls,text:p.get('chat-transcript').textContent,batch:p.run('planningBatch'),no:no.get('chat-transcript').textContent,noCalls:no.calls,notready}));
''')
        self.assertEqual([c['cmd'] for c in data['calls']],['model-status','model-start','message-turn'])
        self.assertEqual(data['calls'][-1]['text'],'What day will it be?')
        self.assertIn('not proof',data['text']);self.assertIn('UNKNOWN_DATE_COMPLETE_BODY',data['text'])
        self.assertIsNone(data['batch']);self.assertIn('Nothing was sent',data['no'])
        self.assertEqual(data['notready'],[['model-status'],['model-status']])

    def test_rendered_quote_must_match_complete_body_and_host_citation(self):
        rows=self.run_script(r'''
 const base={status:'message-answer-evidence',profile:'gmail-whole-part-answer-v1',authority:'unverified model-selected source passage',schedule_eligible:false,human_role:null,time:null,signup:'unverified',effects:[],quote:'COMPLETE_QUOTE',body_evidence:[{part_path:'payload',text:'COMPLETE_QUOTE'}],attachment:{source_id:'message:synthetic'},citation:{basis:'gmail-decoded-part-v1',offset_basis:'decoded-utf8-bytes',part_path:'payload',quote_start:0,quote_end:14,revision:'selected-gmail-message-v1',grant_generation:1,store_epoch:'epoch',resource_sha256:'a'.repeat(64),decoded_sha256:'b'.repeat(64),source_id:'message:synthetic'},turn:{intent:'message.answer'}};
 const rows=[];for(const change of [{},{quote:'BAD_QUOTE_SENTINEL'},{signup:'confirmed'},{effects:[{}]},{body_evidence:[{part_path:'payload',text:'DIFFERENT_BODY'}]},{citation:{...base.citation,source_id:'message:other'}},{citation:{...base.citation,quote_end:4}}]){const p=await boot();p.run('renderMessageTurn('+JSON.stringify({...base,...change})+',"fixture")');rows.push(p.get('chat-transcript').textContent);}
 process.stdout.write(JSON.stringify(rows));
''')
        self.assertIn('COMPLETE_QUOTE',rows[0]);self.assertIn('relevance and completeness are not verified',rows[0])
        for row in rows[1:]:
            self.assertNotIn('BAD_QUOTE_SENTINEL',row);self.assertNotIn('COMPLETE_QUOTE',row)
            self.assertIn('unavailable',row)

    def test_late_answer_after_clear_or_source_switch_is_discarded(self):
        rows=self.run_script(r'''
 const rows=[];for(const change of ['clear','source']){const p=await boot(),held=deferred();p.run('activeAttachment={id:"old",filename:"fixture.json",kind:"message"};modelState="ready"');p.handlers['message-turn']=()=>held.promise;p.get('chat-text').value='What is the location?';const pending=p.run('sendChat({preventDefault(){}})');await flush();if(change==='clear')await p.run('clearChat()');else p.run('selectAttachment({id:"new",filename:"new.json",kind:"message",eligible:true})');held.resolve({status:'insufficient-evidence',profile:'gmail-whole-part-answer-v1',authority:'unverified model-selected source passage',schedule_eligible:false,human_role:null,time:null,signup:'unverified',effects:[],quote:null,citation:null,body_evidence:[{part_path:'payload',text:'LATE_BODY_SENTINEL'}],turn:{intent:'message.answer'}});await pending;rows.push({text:p.get('chat-transcript').textContent,selection:p.run('activeAttachment')});}process.stdout.write(JSON.stringify(rows));
''')
        for row in rows:self.assertNotIn('LATE_BODY_SENTINEL',row['text'])
        self.assertEqual(rows[1]['selection']['id'],'new')
