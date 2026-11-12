"""Peer adversarial probes: one-chat planning-preference integration (4 closed routes + actual app.js).

REAL localhost HTTP via the disposable test server (fixed agent clock, real admitted reviewed
source, synthetic note), and the fake Node DOM driver over the actual app.js. No model, browser,
account, external network, install, registry or settings. Saved windows are absolute caller
preferences for explicit reuse only: no automatic use, recurrence or verified availability.
"""
import json
from pathlib import Path
import subprocess
import unittest

from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER
from tests.test_local_work_exclusion_peer import FIXED, admit

BASE = Path(__file__).resolve().parents[1]
START, END = '2030-12-03T14:00:00Z', '2030-12-03T17:30:00Z'


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def ready(self):
        admit(self.server.broker)
        self.clock = [FIXED]
        self.server.agent.clock = lambda: self.clock[0]
        saved = self.post({'cmd': 'local-memory-save', 'kind': 'goal', 'text': 'Synthetic afternoon note'})[1]
        self.note = saved['records'][0]
        self.fields = dict(selection_proof=self.note['selection_proof'],note_id=self.note['id'], store_epoch=saved['store_epoch'], kind='goal', text=self.note['text'],
                           start=START, end=END)

    def test_real_routes_save_duplicate_list_use_revoke_with_no_automatic_use(self):
        self.ready()
        save = dict(cmd='planning-preference-save', **self.fields)
        for change in ({'extra': 1}, {'start': 7}, {'id': 'x'}):
            self.assertEqual(self.post(dict(save, **change))[0], 400, change)
        self.assertEqual(self.post({'cmd': 'planning-preference-list', 'x': 1})[0], 400)
        first = self.post(save)[1]
        self.assertEqual((first['status'], first['local_change'], first['automatic_use'], first['model_use']),
                         ('planning-preference-saved', 'saved', False, False))
        row = first['records'][0]
        self.assertEqual(set(first), {'status', 'profile', 'store_epoch', 'records', 'scope', 'authority', 'model_use',
                                      'automatic_use', 'effects', 'local_change', 'target_id', 'retention'})
        self.assertEqual(set(row), {'id', 'note_id', 'store_epoch', 'kind', 'text', 'start', 'end', 'selection_proof'})
        self.assertEqual(self.post(save)[1]['status'], 'planning-preference-already-saved')
        self.assertEqual(self.post({'cmd': 'planning-preference-list'})[1]['records'], [row])
        plain = self.post({'cmd': 'reviewed-day-plan'})[1]                      # ordinary planning never auto-uses it
        self.assertNotIn('work_exclusion', json.dumps(plain))
        used = self.post(dict(cmd='planning-preference-plan', **row))[1]
        self.assertEqual(set(used), {'status', 'preference', 'proposal', 'effects'})
        proposal = used['proposal']['plan']['data']['proposal']
        self.assertEqual([(b['start'], b['end']) for b in proposal['blocks'] if b['kind'] == 'work'],
                         [('2030-12-03T17:30:00Z', '2030-12-03T18:00:00Z')])
        self.assertEqual(self.post({'cmd': 'planning-preference-list'})[1]['records'], [row])   # use saved nothing new
        self.assertEqual(self.post(dict(cmd='planning-preference-revoke', **row))[1]['status'], 'planning-preference-revoked')
        self.assertEqual(self.post({'cmd': 'planning-preference-list'})[1]['records'], [])
        self.assertEqual(self.post(dict(cmd='planning-preference-plan', **row))[1]['status'], 'rejected')
        self.assertEqual((self.predictor.requests, self.predictor.starts, self.server.companion._history), ([], 0, []))

    def test_real_routes_host_clock_current_note_and_proof_refusals(self):
        self.ready()
        save = dict(cmd='planning-preference-save', **self.fields)
        self.clock[0] = FIXED.replace(hour=14, minute=0, second=30)              # host clock past the start
        self.assertEqual(self.post(save)[1]['reason'], 'planning-preference-save-not-applied')
        self.clock[0] = FIXED
        row = self.post(save)[1]['records'][0]
        for key, value in (('text', 'Synthetic afternoon notE'), ('start', '2030-12-03T14:01:00Z'), ('kind', 'preference')):
            self.assertEqual(self.post(dict(cmd='planning-preference-plan', **dict(row, **{key: value})))[1]['status'], 'rejected', key)
            self.assertEqual(self.post(dict(cmd='planning-preference-revoke', **dict(row, **{key: value})))[1]['reason'],
                             'planning-preference-revoke-not-applied', key)
        self.post({'cmd': 'local-memory-forget', 'selection_proof': self.note['selection_proof'], 'id': self.note['id'], 'store_epoch': self.fields['store_epoch'],
                   'kind': 'goal', 'text': self.note['text']})
        self.assertEqual(self.post(save)[1]['reason'], 'planning-preference-save-not-applied')   # note no longer current
        self.assertEqual(self.post({'cmd': 'planning-preference-list'})[1]['records'], [])


SCRIPT = _DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}',
    'createElement(tag){const e=new El();e.tag=tag;return e;}') + r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const N='00000000-0000-4000-8000-00000000000a',P='00000000-0000-4000-8000-00000000000b',E='00000000-0000-4000-8000-0000000000e0';
const S='2030-12-03T14:00:00Z',F='2030-12-03T17:30:00Z';
const memRetention='Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.';
const prefRetention='At most 64 retained preferences including revoked and old-epoch rows. Revocation excludes retrieval; it does not purge bytes or reclaim capacity.';
const winDisclosure='Only the UTC window you entered was applied to flexible reviewed work for this proposal. It was not inferred from the statement; fixed events, deadlines and priorities were not changed. This is not a calendar event or verified unavailability. Nothing was saved, scheduled or sent.';
const note={id:N,kind:'goal',text:'Synthetic afternoon note',selection_proof:'f'.repeat(64)};
const pref={id:P,note_id:N,store_epoch:E,kind:'goal',text:'Synthetic afternoon note',start:S,end:F,selection_proof:'f'.repeat(64)};
const mem=(status,records,change='none',target=null)=>({status,profile:'local-user-statements-launch-v2',store_epoch:E,scope:'this-local-Imperium-state',authority:'caller-authored-context-only',world_truth:'not-verified',completion:'not-tracked',local_change:change,records,target_id:target,retention:memRetention,model_use:false,external_effects:[]});
const prefs=(status,records,change='none',target=null)=>({status,profile:'explicit-absolute-work-preferences-launch-v2',store_epoch:E,records,scope:'absolute-UTC-window; explicit selection required for every proposal',authority:'caller-entered-preference-only',model_use:false,automatic_use:false,effects:[],local_change:change,target_id:target,retention:prefRetention});
const plan=()=>({status:'saved-work-exclusion-plan',preference:prefs('planning-preference-selected',[pref]),effects:[],
 proposal:{status:'local-memory-window-plan',profile:'selected-work-exclusion-launch-v2',statement:mem('local-memory-selected',[note],'none',N),
  plan:{status:'answered',reply:'PLAN_REPLY_CANARY',tool:'day.reviewed',data:{work_exclusion:{start:S,end:F},proposal:{work_exclusion:{start:S,end:F},blocks:[{id:'w',title:'Essay',start:'2030-12-03T17:30:00Z',end:'2030-12-03T18:00:00Z',kind:'work'}]}},authority:'read-only-tools',effects:[],history_scope:'explicit host plan; no model or history mutation'},
  model_use:false,allocation_uses_statement:false,allocation_uses_explicit_window:true,selection_scope:'this-response-only',effects:[],schedule_eligible:false,disclosure:winDisclosure,work_exclusion:{start:S,end:F},persisted:false}});
const text=p=>p.get('chat-transcript').textContent;
const body=({cmd,...rest})=>rest;   // request body minus the command name
const btn=(p,t)=>walk(p.get('chat-transcript')).filter(x=>x.textContent===t&&typeof x.listeners.click==='function');
const live=(p,t)=>btn(p,t).filter(x=>!x.disabled).slice(-1)[0];   // newest enabled control (older views are stale)
const inputs=p=>walk(p.get('chat-transcript')).filter(x=>x.tag==='input');
const cmds=p=>p.calls.map(c=>c.cmd).filter(c=>c!=='model-status');
async function say(p,t){p.get('chat-text').value=t;await p.run('sendChat({preventDefault(){}})');}
async function page(h={}){const p=await boot();p.handlers['local-memory-list']=()=>mem('local-memory-list',[note]);
 p.handlers['planning-preference-list']=h.list||(()=>prefs('planning-preference-list',[pref]));
 p.handlers['planning-preference-save']=h.save||(x=>prefs('planning-preference-saved',[{id:P,...body(x)}],'saved'));
 p.handlers['planning-preference-plan']=h.plan||(()=>plan());
 p.handlers['planning-preference-revoke']=h.revoke||(x=>prefs('planning-preference-revoked',[],'retrieval-excluded',x.id));return p;}
async function saveForm(p){await say(p,'show local memory');btn(p,'Review one-time work exclusion')[0].listeners.click();const [s,e]=inputs(p);s.value=S;e.value=F;return btn(p,'Save window for later today')[0];}
(async()=>{
 const out={};
 // 1. Positive path: blank form -> explicit Save (double click = one request), list -> Use, list -> Revoke.
 {const p=await page();const b=await saveForm(p);out.blank=inputs(p).length===2;const a=b.listeners.click(),c=b.listeners.click();await a;await c;
  out.saved={text:text(p).includes('Saved this absolute UTC window for explicit reuse later today'),cmds:cmds(p)};
  await say(p,'show planning preferences');out.listCmds=cmds(p);
  const u=live(p,'Use this saved window for one proposal');const x=u.listeners.click(),y=u.listeners.click();await x;await y;
  out.use={text:text(p),cmds:cmds(p),busy:p.run('chatBusy')};
  await say(p,'show my planning preferences');await live(p,'Revoke this saved window').listeners.click();
  out.revoke={text:text(p).includes('Excluded this saved window from future retrieval'),cmds:cmds(p)};}
 {const p=await page({save:x=>prefs('planning-preference-already-saved',[{id:P,...body(x)}])});await (await saveForm(p)).listeners.click();out.already=text(p).includes('This exact active window is already saved');}
 // 2. Poisoned packets: list, save, use, revoke.
 out.poison={};
 const bad={
  'list extra key':{list:()=>({...prefs('planning-preference-list',[pref]),extra:1})},
  'list automatic_use':{list:()=>({...prefs('planning-preference-list',[pref]),automatic_use:true})},
  'list row epoch drift':{list:()=>prefs('planning-preference-list',[{...pref,store_epoch:P}])},
  'list duplicate ids':{list:()=>prefs('planning-preference-list',[pref,{...pref}])},
  'list numeric date':{list:()=>prefs('planning-preference-list',[{...pref,start:0}])},
  'list seconds date':{list:()=>prefs('planning-preference-list',[{...pref,start:'2030-12-03T14:00:30Z'}])},
  'list LS text':{list:()=>prefs('planning-preference-list',[{...pref,text:'a b'}])}};
 for(const [name,h] of Object.entries(bad)){const p=await page(h);await say(p,'show planning preferences');out.poison[name]={buttons:btn(p,'Use this saved window for one proposal').length,listed:text(p).includes('UTC '+S)};}
 out.usePoison={};
 const badUse={
  'selected start drift':()=>({...plan(),preference:prefs('planning-preference-selected',[{...pref,start:'2030-12-03T14:01:00Z'}])}),
  'selected id drift':()=>({...plan(),preference:prefs('planning-preference-selected',[{...pref,id:N}])}),
  'proposal window drift':()=>{const v=plan();v.proposal.work_exclusion={start:S,end:'2030-12-03T17:31:00Z'};return v;},
  'work inside window':()=>{const v=plan();v.proposal.plan.data.proposal.blocks=[{id:'w',title:'Essay',start:S,end:F,kind:'work'}];return v;},
  'outer effects':()=>({...plan(),effects:['sent']}),
  'outer extra':()=>({...plan(),extra:true})};
 for(const [name,h] of Object.entries(badUse)){const p=await page({plan:h});await say(p,'show planning preferences');await btn(p,'Use this saved window for one proposal')[0].listeners.click();out.usePoison[name]={shown:text(p).includes('PLAN_REPLY_CANARY'),busy:p.run('chatBusy')};}
 {const p=await page({revoke:x=>prefs('planning-preference-revoked',[],'retrieval-excluded',N)});await say(p,'show planning preferences');await btn(p,'Revoke this saved window')[0].listeners.click();out.revokePoison=text(p).includes('Excluded this saved window');}
 {const p=await page({save:x=>prefs('planning-preference-saved',[{id:P,...body(x),end:'2030-12-03T17:31:00Z'}],'saved')});await (await saveForm(p)).listeners.click();out.savePoison=text(p).includes('Saved this absolute UTC window');}
 // 3. Stale controls, late replies, cue exactness.
 {const p=await page();await say(p,'show planning preferences');const u=btn(p,'Use this saved window for one proposal')[0];await p.run('clearChat()');const n=p.calls.length;await u.listeners.click();out.staleClear={extra:p.calls.length-n,disabled:u.disabled};}
 {const p=await page();const d=deferred();p.handlers['planning-preference-plan']=()=>d.promise;await say(p,'show planning preferences');const pending=btn(p,'Use this saved window for one proposal')[0].listeners.click();await flush();await p.run('stopModel()');d.resolve(plan());await pending;out.lateStop={shown:text(p).includes('PLAN_REPLY_CANARY'),busy:p.run('chatBusy')};}
 out.cues={};
 for(const t of ['show planning preferences','Show My Planning Preferences.','show planning preference','please show my planning preferences now']){const p=await page();p.run('modelState="ready"');p.handlers['agent-chat']=()=>({status:'answered',reply:'x',authority:'text-only',tool:'none'});await say(p,t);out.cues[t]=cmds(p);}
 // 4. Refusal wording by reason.
 out.wording={};
 for(const [name,action,reason] of [['save not applied','save','planning-preference-save-not-applied'],['save unknown','save','planning-preference-unavailable-or-outcome-unknown'],['use refused','plan','planning-preference-plan-unavailable-or-changed'],['list refused','list','planning-preference-unavailable-or-changed']]){
  const r=()=>({status:'rejected',reason,authority:'text-only'});const p=await page({[action]:r});
  if(action==='save')await (await saveForm(p)).listeners.click();else{await say(p,'show planning preferences');if(action==='plan')await btn(p,'Use this saved window for one proposal')[0].listeners.click();}
  const t=text(p);out.wording[name]={notApplied:t.includes('was not applied'),mayCommitted:t.includes('A write may already have committed')};}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exitCode=1;});
'''


class DOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(['node', '-e', SCRIPT, str(BASE / 'ui' / 'app.js')], capture_output=True, text=True, timeout=60)
        if result.returncode or not result.stdout:
            raise AssertionError(result.stderr[-2000:])
        cls.v = json.loads(result.stdout)

    def test_actual_app_positive_path_one_shot_and_reuse_disclosure(self):
        v = self.v
        self.assertTrue(v['blank'])
        self.assertEqual(v['saved'], {'text': True, 'cmds': ['local-memory-list', 'planning-preference-save']})
        self.assertEqual(v['listCmds'][-1], 'planning-preference-list')
        self.assertNotIn('planning-preference-plan', v['listCmds'])              # listing never auto-uses
        self.assertIn('PLAN_REPLY_CANARY', v['use']['text'])
        self.assertIn('The existing preference remains stored', v['use']['text'])
        self.assertIn('No additional preference, proposal or calendar event was saved', v['use']['text'])
        self.assertEqual(v['use']['cmds'].count('planning-preference-plan'), 1)  # double click -> one request
        self.assertFalse(v['use']['busy'])
        self.assertTrue(v['revoke']['text'])
        self.assertEqual(v['revoke']['cmds'][-1], 'planning-preference-revoke')
        self.assertTrue(v['already'])

    def test_actual_app_poisoned_packets_render_nothing(self):
        for name, item in self.v['poison'].items():
            self.assertEqual(item, {'buttons': 0, 'listed': False}, name)
        for name, item in self.v['usePoison'].items():
            self.assertEqual(item, {'shown': False, 'busy': False}, name)
        self.assertFalse(self.v['revokePoison'])
        self.assertFalse(self.v['savePoison'])

    def test_actual_app_stale_late_cues_and_refusal_wording(self):
        v = self.v
        self.assertEqual(v['staleClear'], {'extra': 0, 'disabled': True})
        self.assertEqual(v['lateStop'], {'shown': False, 'busy': False})
        self.assertEqual(v['cues']['show planning preferences'], ['planning-preference-list'])
        self.assertEqual(v['cues']['Show My Planning Preferences.'], ['planning-preference-list'])
        self.assertEqual(v['cues']['show planning preference'], [])               # near-miss: note only, no AI
        self.assertEqual(v['cues']['please show my planning preferences now'], [])
        w = v['wording']
        self.assertEqual(w['save not applied'], {'notApplied': True, 'mayCommitted': False})
        self.assertEqual(w['save unknown'], {'notApplied': False, 'mayCommitted': True})
        # PRIMARY regression (§78 W1): read-only Use/List must not suggest a preference write committed.
        self.assertEqual(w['use refused'], {'notApplied': False, 'mayCommitted': False})
        self.assertEqual(w['list refused'], {'notApplied': False, 'mayCommitted': False})


if __name__ == '__main__':
    unittest.main()
