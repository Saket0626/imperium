"""Real HTTP/current store and actual app.js; synthetic text, no inference."""
import copy,json,subprocess,unittest
from pathlib import Path
from tests import test_web_chat as http_helpers
from tests import test_local_work_exclusion as old
from tests.test_local_work_exclusion_peer import admit,FIXED

class HTTPTests(unittest.TestCase):
    setUp=http_helpers.ChatHTTPTests.setUp
    tearDown=http_helpers.ChatHTTPTests.tearDown
    post=http_helpers.ChatHTTPTests.post
    def fields(self):
        self.server.agent.clock=lambda:FIXED
        s=self.post(dict(cmd='local-memory-save',kind='goal',text=' Synthetic exact note '))[1];r=s['records'][0]
        return dict(selection_proof=r['selection_proof'],note_id=r['id'],store_epoch=s['store_epoch'],kind=r['kind'],text=r['text'],start='2030-12-03T14:00:00Z',end='2030-12-03T17:30:00Z')
    def test_closed_routes_persist_and_explicit_reuse_real_allocation_no_model(self):
        f=self.fields();admit(self.server.broker)
        for cmd in ('planning-preference-save','planning-preference-list','planning-preference-plan','planning-preference-revoke'):
            self.assertEqual(self.post(dict(cmd=cmd,**f,extra=True))[0],400)
        saved=self.post(dict(cmd='planning-preference-save',**f))[1];r=saved['records'][0]
        self.assertEqual(saved['status'],'planning-preference-saved');self.assertEqual(self.post(dict(cmd='planning-preference-save',**f))[1]['records'],[r])
        self.post(dict(cmd='chat-clear'));self.assertEqual(self.post(dict(cmd='planning-preference-list'))[1]['records'],[r])
        ordinary=self.post(dict(cmd='reviewed-day-plan'))[1];self.assertNotIn('work_exclusion',ordinary['data'])
        out=self.post(dict(cmd='planning-preference-plan',**r))[1]
        self.assertEqual(out['status'],'saved-work-exclusion-plan');self.assertEqual(out['preference']['records'],[r])
        work=[b for b in out['proposal']['plan']['data']['proposal']['blocks'] if b['kind']=='work']
        self.assertEqual([(b['start'],b['end']) for b in work],[('2030-12-03T17:30:00Z','2030-12-03T18:00:00Z')])
        self.assertEqual(self.post(dict(cmd='reviewed-day-plan'))[1],ordinary)
        self.assertEqual(self.post(dict(cmd='planning-preference-revoke',**r))[1]['local_change'],'retrieval-excluded')
        self.assertEqual(self.post(dict(cmd='planning-preference-list'))[1]['records'],[])
        self.assertEqual(self.post(dict(cmd='planning-preference-plan',**r))[1]['status'],'rejected')
        self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.agent._history,[]);self.assertEqual(self.server.broker.effects(),[])
    def test_bad_proofs_expired_clock_and_empty_plan_refuse_no_effect(self):
        f=self.fields();saved=self.post(dict(cmd='planning-preference-save',**f))[1];r=saved['records'][0]
        self.assertEqual(self.post(dict(cmd='planning-preference-plan',**r))[1]['status'],'rejected')
        for k,v in [('text','changed'),('note_id',r['id']),('end',f['start'])]:
            bad=dict(r,**{k:v});self.assertEqual(self.post(dict(cmd='planning-preference-revoke',**bad))[1]['status'],'rejected')
        self.server.agent.clock=lambda:FIXED.replace(hour=15)
        self.assertEqual(self.post(dict(cmd='planning-preference-save',**f))[1]['reason'],'planning-preference-save-not-applied')
        self.assertEqual(self.post(dict(cmd='planning-preference-list'))[1]['records'],[r]);self.assertEqual(self.predictor.requests,[])

SCRIPT=old.SCRIPT.split('(async()=>{')[0]+r'''
const prefid='00000000-0000-4000-8000-000000000005';
const prefrow=()=>({id:prefid,note_id:id,store_epoch:epoch,kind:row().kind,text:row().text,...win,selection_proof:'f'.repeat(64)});
const prefpacket=(p,status='planning-preference-list',records=[prefrow()],change='none',target=null)=>({status,profile:'explicit-absolute-work-preferences-launch-v2',store_epoch:epoch,records,scope:'absolute-UTC-window; explicit selection required for every proposal',authority:'caller-entered-preference-only',model_use:false,automatic_use:false,effects:[],local_change:change,target_id:target,retention:p.run('planningPreferenceRetention')});
const composite=p=>({status:'saved-work-exclusion-plan',preference:prefpacket(p,'planning-preference-selected'),proposal:result(p),effects:[]});
async function prefs(){const p=await ready();p.handlers['planning-preference-list']=()=>prefpacket(p);p.handlers['planning-preference-save']=()=>prefpacket(p,'planning-preference-saved',[prefrow()],'saved');p.handlers['planning-preference-revoke']=()=>prefpacket(p,'planning-preference-revoked',[],'retrieval-excluded',prefid);p.handlers['planning-preference-plan']=()=>composite(p);return p;}
(async()=>{
 const out={};
 {const p=await prefs();review(p);out.empty=inputs(p).map(x=>x.value);fill(p);const save=btn(p,'Save window for later today');await save.listeners.click();await save.listeners.click();out.saved={calls:p.calls,text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')};const use=btn(p,'Use this saved window for one proposal');await use.listeners.click();await use.listeners.click();out.used={calls:p.calls,text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')};}
 {const p=await prefs();await send(p,'show my planning preferences');const b=btn(p,'Revoke this saved window');await b.listeners.click();await b.listeners.click();out.revoked={calls:p.calls.map(x=>x.cmd),text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')};}
 out.setup=[];
 for(const mode of ['old','late','late-list','fresh']){
   const p=await prefs(),entered=deferred(),held=deferred();
   const change=async()=>{
     await p.get('open-account-setup').listeners.click();
     await p.get('skip-account-setup').listeners.click();
   };
   if(mode==='late-list'){
     p.handlers['planning-preference-list']=()=>{entered.resolve();return held.promise;};
     const listing=send(p,'show planning preferences');
     await entered.promise;
     await change();
     held.resolve(prefpacket(p));
     await listing;
     out.setup.push({listed:Boolean(btn(p,'Use this saved window for one proposal')),busy:p.run('chatBusy')});
     continue;
   }
   await send(p,'show planning preferences');
   const use=btn(p,'Use this saved window for one proposal');
   if(mode==='late')p.handlers['planning-preference-plan']=()=>{entered.resolve();return held.promise;};
   if(mode==='old')await change();
   const work=use.listeners.click();
   if(mode==='late'){await entered.promise;await change();held.resolve(composite(p));}
   await work;
   out.setup.push({reads:p.calls.filter(q=>q.cmd==='planning-preference-plan').length,
     shown:p.get('chat-transcript').textContent.includes('APPLIED_WINDOW_CANARY'),busy:p.run('chatBusy')});
 }
 out.bad=[];
 for(const poison of [v=>({...v,automatic_use:true}),v=>({...v,effects:['sent']}),v=>({...v,extra:true}),v=>({...v,records:[{...prefrow(),start:0}]}),v=>({...v,records:[{...prefrow(),text:'PRIVATE_CANARY'}]}),v=>({...v,records:[{...prefrow(),note_id:prefid}]}),v=>({...v,store_epoch:prefid})]) {const p=await prefs();review(p);fill(p);p.handlers['planning-preference-save']=()=>poison(prefpacket(p,'planning-preference-saved',[prefrow()],'saved'));await btn(p,'Save window for later today').listeners.click();out.bad.push({text:p.get('chat-transcript').textContent,button:!!btn(p,'Use this saved window for one proposal')});}
 out.planBad=[];
 for(const poison of [v=>({...v,extra:true}),v=>({...v,preference:{...v.preference,records:[{...prefrow(),id:epoch}]}}),v=>({...v,proposal:{...v.proposal,persisted:true}}),v=>({...v,proposal:{...v.proposal,plan:{...v.proposal.plan,reply:'PRIVATE_CANARY',data:{...v.proposal.plan.data,proposal:{...v.proposal.plan.data.proposal,blocks:[{id:'w',title:'Poison',start:0,end:1,kind:'work'}]}}}}})]) {const p=await prefs();await send(p,'show planning preferences');p.handlers['planning-preference-plan']=()=>poison(composite(p));await btn(p,'Use this saved window for one proposal').listeners.click();out.planBad.push(p.get('chat-transcript').textContent);}
 out.stale=[];
 for(const change of [p=>p.run('clearChat()'),p=>p.run('stopModel()'),p=>send(p,'show local memory'),p=>p.run('selectAttachment({id:"00000000-0000-4000-8000-000000000004",filename:"synthetic.txt",kind:"text",eligible:true})')]){const p=await prefs();await send(p,'show planning preferences');const use=btn(p,'Use this saved window for one proposal'),revoke=btn(p,'Revoke this saved window');await change(p);const before=p.calls.length;await use.listeners.click();await revoke.listeners.click();out.stale.push(p.calls.length-before);}
 {const p=await prefs();review(p);fill(p);const d=deferred();p.handlers['planning-preference-save']=()=>d.promise;const pending=btn(p,'Save window for later today').listeners.click();await flush();await p.run('clearChat()');const newer=deferred();p.handlers['planning-preference-list']=()=>newer.promise;const next=send(p,'show planning preferences');await flush();d.resolve(prefpacket(p,'planning-preference-saved',[prefrow()],'saved'));await pending;out.late={text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')};newer.resolve(prefpacket(p));await next;out.finalBusy=p.run('chatBusy');}
 {const p=await prefs();review(p);fill(p);btn(p,'Cancel work exclusion').listeners.click();await btn(p,'Save window for later today').listeners.click();out.cancel=p.calls.filter(x=>x.cmd==='planning-preference-save').length;}
 {const p=await prefs();p.handlers['planning-preference-save']=()=>{throw Error('PRIVATE_CANARY')};review(p);fill(p);await btn(p,'Save window for later today').listeners.click();out.error={text:p.get('chat-transcript').textContent,calls:p.calls.filter(x=>x.cmd==='planning-preference-save').length,busy:p.run('chatBusy')};}
 out.near=[];for(const text of ['please show my planning preference','show planning preferences SECRET_CANARY']) {const p=await prefs();p.run('modelState="ready"');await send(p,text);out.near.push(p.calls.map(x=>x.cmd));}
 out.readFailures=[];
 for(const mode of ['list','plan']) for(const failure of ['refused','malformed','network']){const p=await prefs();if(mode==='plan')await send(p,'show planning preferences');p.handlers['planning-preference-'+mode]=()=>{if(failure==='network')throw Error('PRIVATE_CANARY');return failure==='refused'?{status:'rejected',reason:'planning-preference-unavailable-or-changed'}:{status:'wrong'};};if(mode==='list')await send(p,'show planning preferences');else await btn(p,'Use this saved window for one proposal').listeners.click();out.readFailures.push({mode,failure,text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')});}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
class DOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=20)
        if r.returncode or not r.stdout:raise AssertionError(r.stderr)
        cls.v=json.loads(r.stdout)
    def test_saved_window_use_requires_current_setup(self):
        self.assertEqual(self.v['setup'], [
            {'reads': 0, 'shown': False, 'busy': False},
            {'reads': 1, 'shown': False, 'busy': False},
            {'listed': False, 'busy': False},
            {'reads': 1, 'shown': True, 'busy': False},
        ])

    def test_save_then_explicit_use_exact_once_no_ai(self):
        v=self.v;self.assertEqual(v['empty'],['','']);calls=v['used']['calls']
        self.assertEqual([c['cmd'] for c in calls],['model-status','local-memory-list','planning-preference-save','planning-preference-plan'])
        save=next(c for c in calls if c['cmd']=='planning-preference-save');self.assertEqual(set(save),{'cmd','note_id','store_epoch','kind','text','start','end','selection_proof'})
        self.assertIn('APPLIED_WINDOW_CANARY',v['used']['text']);self.assertFalse(v['used']['busy']);self.assertIn('64 retained',v['saved']['text'])
    def test_list_revoke_cancel_and_near_miss_no_model(self):
        self.assertEqual(self.v['revoked']['calls'],['model-status','local-memory-list','planning-preference-list','planning-preference-revoke'])
        self.assertFalse(self.v['revoked']['busy']);self.assertEqual(self.v['cancel'],0)
        self.assertEqual(self.v['near'],[['model-status','local-memory-list']]*2)
    def test_all_packets_validate_before_prose_or_controls(self):
        for item in self.v['bad']:self.assertFalse(item['button']);self.assertNotIn('PRIVATE_CANARY',item['text'])
        for text in self.v['planBad']:self.assertNotIn('APPLIED_WINDOW_CANARY',text);self.assertNotIn('PRIVATE_CANARY',text)
    def test_stale_controls_late_write_reply_new_busy_and_opaque_error(self):
        self.assertEqual(self.v['stale'],[0]*4);self.assertTrue(self.v['late']['busy']);self.assertFalse(self.v['finalBusy'])
        self.assertNotIn('Saved this absolute',self.v['late']['text']);self.assertNotIn('PRIVATE_CANARY',self.v['error']['text'])
        self.assertEqual(self.v['error']['calls'],1);self.assertFalse(self.v['error']['busy'])
    def test_read_only_failures_never_suggest_uncertain_preference_writes(self):
        for item in self.v['readFailures']:
            self.assertNotIn('write may',item['text'].lower());self.assertNotIn('PRIVATE_CANARY',item['text'])
            self.assertNotIn('APPLIED_WINDOW_CANARY',item['text']);self.assertFalse(item['busy'])
            if item['failure']!='malformed' or item['mode']=='list':self.assertIn('This request did not save or revoke a preference',item['text'])
if __name__=='__main__':unittest.main()
