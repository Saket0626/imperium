"""Read-only connection preparation / actual localhostHTTP + synthetic app DOM."""
import copy,json,subprocess,threading,unittest
from pathlib import Path
from unittest.mock import patch
from imperium.canvas_connection_setup import connection_options,CANVAS_ORIGIN,CanvasPublicClient
from imperium.scoped_browser_selection import ScopedBrowserSelection
from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER

class OptionsTests(unittest.TestCase):
    def snap(self,**kw):
        v=dict(origin=CANVAS_ORIGIN,scope='selected-browser-text',authority='local-consent-only',phase='disabled',generation=0,remaining_seconds=0)
        v.update(kw);return v
    def test_closed_options_never_connect_grant_read_write_or_model(self):
        v=self.snap();before=copy.deepcopy(v);out=connection_options(v)
        self.assertEqual(v,before);self.assertEqual(len(out),15);self.assertEqual(out['browser_reader'],'configured')
        self.assertEqual(out['api_connection'],'not-configured');self.assertEqual(out['effects'],[])
        for flag in ['account_connected','permission_issued','source_read','account_write','send_capable']:self.assertIs(out[flag],False)
        self.assertEqual(connection_options()['browser_reader'],'unavailable')
        self.assertEqual(connection_options(self.snap(phase='closed'))['browser_reader'],'closed')
    def test_exact_origin_and_bad_snapshot_fail_closed_without_private_echo(self):
        for origin in ['https://elearning.utdallas.edu',CANVAS_ORIGIN+'/',CANVAS_ORIGIN+':443','https://UTDALLAS.instructure.com',CANVAS_ORIGIN+'.evil.example']:
            self.assertEqual(connection_options(self.snap(origin=origin))['browser_reader'],'different-site')
        for change in [dict(phase='private-canary'),dict(generation=True),dict(remaining_seconds=True),dict(remaining_seconds=float('nan')),
                       dict(remaining_seconds=float('inf')),dict(remaining_seconds=10**1000),dict(phase='active',remaining_seconds=0),dict(scope='account')]:
            self.assertEqual(connection_options(self.snap(**change))['browser_reader'],'unavailable')
            self.assertNotIn('private-canary',repr(connection_options(self.snap(**change))))

class HTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def test_closed_read_only_route_default_and_exact_reader_without_grant(self):
        before=self.server.broker.inspect_state()
        for extra in [{'url':'https://evil.example'},{'allow':True},{'account':'42'}]:
            self.assertEqual(self.post(dict(cmd='canvas-connection-options',**extra))[0],400)
        self.assertEqual(self.post({'cmd':'canvas-connection-options'})[1]['browser_reader'],'unavailable')
        self.assertEqual(self.server.broker.inspect_state(),before)
        group=ScopedBrowserSelection(self.server.broker,CANVAS_ORIGIN)
        self.server.browser_selections=group
        snap=group.snapshot();out=self.post({'cmd':'canvas-connection-options'})[1]
        self.assertEqual(out['browser_reader'],'configured');self.assertEqual(group.snapshot(),snap)
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.companion._history,[])
        self.assertEqual(self.server.broker.effects(),[])
    def test_native_options_follow_publisher_origin_without_a_default_school(self):
        self.server.native_canvas_options = True
        self.server.browser_selections = ScopedBrowserSelection(self.server.broker, CANVAS_ORIGIN)
        command = {'cmd': 'canvas-connection-options'}
        out = self.post(command)[1]
        self.assertIsNone(out['canvas_origin'])
        self.assertEqual(out['browser_reader'], 'different-site')

        for origin in ('https://canvas.first.example', 'https://lms.second.example'):
            with self.subTest(origin=origin):
                self.server.canvas_publisher_client = CanvasPublicClient(
                    origin, '123', 'https://publisher.example/oauth/canvas',
                    ('url:GET|/api/v1/courses',))
                self.assertEqual(self.post(command)[1]['browser_reader'], 'different-site')
                self.server.browser_selections = ScopedBrowserSelection(self.server.broker, origin)
                self.assertEqual(self.post(command)[1], dict(
                    status='canvas-connection-options', profile='native-canvas-connection-options-v1',
                    canvas_origin=origin, browser_reader='configured', api_connection='publisher-configured'))

    def test_snapshot_failure_wrong_origin_and_closed_do_not_echo_or_issue(self):
        group=ScopedBrowserSelection(self.server.broker,'https://example.com');self.server.browser_selections=group
        self.assertEqual(self.post({'cmd':'canvas-connection-options'})[1]['browser_reader'],'different-site')
        with patch.object(group,'snapshot',side_effect=RuntimeError('PRIVATE_CANARY')):
            result=self.post({'cmd':'canvas-connection-options'})[1]
        self.assertEqual(result['browser_reader'],'unavailable');self.assertNotIn('PRIVATE_CANARY',repr(result))
        group.close();self.assertEqual(self.post({'cmd':'canvas-connection-options'})[1]['browser_reader'],'different-site')

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const options=(s='unavailable')=>({status:'canvas-connection-options',profile:'utd-canvas-connection-options-v1',institution:'The University of Texas at Dallas',sign_in_url:'https://elearning.utdallas.edu/',canvas_origin:'https://utdallas.instructure.com',origin_evidence_url:'https://ets.utdallas.edu/elearning-services/canvas-migration/',origin_status:'institution-linked host; authenticated API unverified',browser_reader:s,api_connection:'not-configured',account_connected:false,permission_issued:false,source_read:false,account_write:false,send_capable:false,effects:[]});
const consent=(origin='https://utdallas.instructure.com')=>({status:'browser-read-consent',origin,scope:'selected-browser-text',authority:'local-consent-only',phase:'disabled',generation:0,remaining_seconds:0});
const buttons=p=>walk(p.get('chat-transcript')).filter(x=>typeof x.listeners.click==='function');
const find=(p,text)=>buttons(p).find(x=>x.textContent===text);
async function send(p,t='connect my canvas'){p.get('chat-text').value=t;await p.run('sendChat({preventDefault(){}})');}
async function page(v=options()){const p=await boot();p.handlers['canvas-connection-options']=()=>v;return p;}
(async()=>{
 const out={};
 {const p=await page();let clicks=0;p.get('attachment-file').click=()=>{clicks++};await send(p);out.initial=p.get('chat-transcript').textContent;out.auto=clicks;
 const pick=find(p,'Choose a course text file');pick.listeners.click();out.sync=clicks;pick.listeners.click();out.once=clicks;out.disabled=buttons(p).every(x=>x.disabled);out.commands=p.calls.map(x=>x.cmd);}
 {const p=await page(options('configured'));p.handlers['browser-read-status']=()=>consent();await send(p);await find(p,'Review selected-page permissions').listeners.click();out.review=p.calls.map(x=>x.cmd);out.permissionText=p.get('chat-transcript').textContent;}
 {const p=await page(options('configured'));p.handlers['browser-read-status']=()=>consent('https://example.com');await send(p);await find(p,'Review selected-page permissions').listeners.click();out.changed=p.get('chat-transcript').textContent;out.changedCommands=p.calls.map(x=>x.cmd);}
 out.bad=[];
 for(const change of [{permission_issued:true},{account_connected:true},{effects:['send']},{canvas_origin:'https://evil.example'},{profile:'evil'},{extra:'PRIVATE_CANARY'}]){const p=await page({...options(),...change});await send(p);out.bad.push({text:p.get('chat-transcript').textContent,buttons:buttons(p).length});}
 out.stale=[];out.late=[];
 const actions={stop:p=>p.run('stopModel()'),clear:p=>p.run('clearChat()'),select:p=>p.run('selectAttachment({id:"00000000-0000-4000-8000-000000000001",filename:"x.txt",kind:"text",eligible:true})'),forget:p=>p.run('forgetAttachment({id:"00000000-0000-4000-8000-000000000001",kind:"text"})'),other:p=>send(p,'show browser text permission')};
 for(const [name,act] of Object.entries(actions)){
  const p=await page(options('configured'));let clicks=0;p.get('attachment-file').click=()=>clicks++;await send(p);const pick=find(p,'Choose a course text file'),review=find(p,'Review selected-page permissions');await act(p);const n=p.calls.length;pick.listeners.click();await review.listeners.click();out.stale.push({name,clicks,extra:p.calls.length-n,disabled:pick.disabled&&review.disabled});
  if(name==='other')continue; // sendChat blocks a second submission while the first is busy; not an accepted interrupt.
  const q=await page();const d=deferred();q.handlers['canvas-connection-options']=()=>d.promise;const pending=send(q);await flush();await act(q);d.resolve(options());await pending;out.late.push({name,text:q.get('chat-transcript').textContent});
 }
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exitCode=1;});
'''

class DOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=30)
        if r.returncode or not r.stdout:raise AssertionError(r.stderr[-2000:])
        cls.v=json.loads(r.stdout)
    def test_actual_chat_setup_file_click_and_permissions_review_have_no_auto_effects(self):
        v=self.v;self.assertIn('Imperium has no school account connection configured',v['initial']);self.assertEqual((v['auto'],v['sync'],v['once']),(0,1,1));self.assertTrue(v['disabled'])
        self.assertEqual(v['commands'],['model-status','canvas-connection-options'])
        self.assertEqual(v['review'],['model-status','canvas-connection-options','browser-read-status'])
        self.assertNotIn('browser-read-issue',v['review']);self.assertIn('Enable for 5 minutes',v['permissionText'])
        self.assertIn('unavailable for the requested site',v['changed']);self.assertNotIn('browser-read-issue',v['changedCommands'])
    def test_bad_receipts_and_all_late_or_stale_views_never_act(self):
        for item in self.v['bad']:
            self.assertEqual(item['buttons'],0);self.assertNotIn('PRIVATE_CANARY',item['text']);self.assertNotIn('Choose how to provide',item['text'])
        for item in self.v['stale']:
            self.assertEqual((item['clicks'],item['extra'],item['disabled']),(0,0,True),item['name'])
        for item in self.v['late']:self.assertNotIn('Choose how to provide',item['text'],item['name'])

if __name__=='__main__':unittest.main()
