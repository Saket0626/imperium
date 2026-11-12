"""Owned local stores and real HTTP; synthetic statements, no model/account."""
import tempfile,unittest,uuid
from unittest.mock import patch
from imperium.broker import Broker,database
from imperium.local_user_memory import LocalUserMemory
from imperium.runtime import RuntimeFault
from imperium.personal_context import PersonalContext
from tests import test_web_chat as helpers

class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.broker=Broker(self.temp.name);self.memory=LocalUserMemory(self.broker)
    def test_exact_durable_local_only_and_forget_not_purge(self):
        text='  Synthetic cafe\u0301 at 08:00; preference not appointment. '
        saved=self.memory.save('preference',text);row=saved['records'][0]
        self.assertEqual(LocalUserMemory(Broker(self.temp.name)).read()['records'],[row]);self.assertEqual(row['text'],text)
        self.assertFalse(saved['model_use']);self.assertEqual(saved['external_effects'],[])
        self.assertEqual(self.broker.effects(),[]);self.assertEqual(self.broker.inspect_state()['grants'],[])
        self.assertEqual(PersonalContext(self.broker).applicable('synthetic.invalid','demo','2030-01-01'),[])
        self.assertEqual(self.memory.forget(row['id'],saved['store_epoch'],row['kind'],row['text'])['local_change'],'retrieval-excluded')
        self.assertEqual(self.memory.read()['records'],[])
        with database(self.broker.task_path) as db:self.assertEqual(db.execute('SELECT text,forgotten FROM local_user_statements').fetchone()[:],(text,1))
        with self.assertRaises(RuntimeFault):self.memory.forget(row['id'],saved['store_epoch'],row['kind'],row['text'])
    def test_forgotten_preference_cannot_return_via_historical_reaffirmation(self):
        text = "I prefer morning meetings."
        saved = self.memory.reaffirm_preference(text, lambda epoch: True)
        row, = saved["records"]
        self.memory.forget(row["id"], saved["store_epoch"], row["kind"], text)
        with self.assertRaisesRegex(RuntimeFault, "^local-memory-invalid-not-applied$"):
            self.memory.reaffirm_preference(text, lambda epoch: True)
        self.assertEqual(self.memory.read()["records"], [])
        self.assertEqual(self.memory.save("preference", text)["status"], "local-memory-saved")

    def test_preference_history_counts_only_selected_chain(self):
        saved = self.memory.save("preference", "Earlier wording")
        self.memory.save("preference", "Unrelated wording")
        epoch = saved["store_epoch"]
        first, = saved["records"]
        second, = self.memory.replace(first["id"], epoch, "preference", first["text"], "Second wording")["records"]
        third, = self.memory.replace(second["id"], epoch, "preference", second["text"], "Third wording")["records"]
        self.assertEqual(self.memory.preference_history(third["id"], epoch, "preference", third["text"]),
                         {"status": "local-memory-preference-history", "revision_count": 3})
        with self.assertRaisesRegex(RuntimeFault, "^local-memory-history-unavailable$"):
            self.memory.preference_history(third["id"], epoch, "goal", third["text"])
        with database(self.broker.task_path) as db:
            db.execute("UPDATE local_user_supersessions SET store_epoch=? WHERE old_id=?",
                       (str(uuid.uuid4()), first["id"]))
        with self.assertRaisesRegex(RuntimeFault, "^local-memory-history-unavailable$"):
            self.memory.preference_history(third["id"], epoch, "preference", third["text"])

    def test_strict_scalar_utf8_bounds(self):
        for kind,text in [(True,'x'),('role','x'),('goal',''),('goal','a\nb'),('goal','a\rb'),('goal','a\x00b'),('goal','\u2028'),('goal','a\tb'),('goal','\u0085'),('goal','é'*257),('goal','\ud800')]:
            with self.subTest(kind=kind,text=repr(text)):
                with self.assertRaises(RuntimeFault):self.memory.save(kind,text)
        self.assertEqual(self.memory.read()['records'],[])
        self.assertEqual(self.memory.save('preference','\ufeff')['records'][0]['text'],'\ufeff')
        self.assertEqual(self.memory.save('goal','é'*256)['records'][0]['text'],'é'*256)
    def test_recovery_epoch_and_stale_forget(self):
        saved=self.memory.save('goal','Synthetic goal; no completed count')
        with database(self.broker.task_path) as db:db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        for call in [self.memory.read,lambda:self.memory.save('goal','late'),lambda:self.memory.forget(saved['records'][0]['id'],saved['store_epoch'],'goal',saved['records'][0]['text'])]:
            with self.assertRaises(RuntimeFault):call()
        with database(self.broker.task_path) as db:
            db.execute("UPDATE meta SET value='0' WHERE key='recovery_required'")
            db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        self.assertEqual(self.memory.read()['records'],[])
        with self.assertRaises(RuntimeFault):self.memory.forget(saved['records'][0]['id'],saved['store_epoch'],'goal',saved['records'][0]['text'])
    def test_total_retention_cap_counts_forgotten(self):
        first=self.memory.save('goal','Synthetic 0');self.memory.forget(first['records'][0]['id'],first['store_epoch'],'goal','Synthetic 0')
        for i in range(99):self.memory.save('preference','Synthetic '+str(i))
        self.assertEqual(len(self.memory.read()['records']),99)
        with self.assertRaises(RuntimeFault):self.memory.save('goal','Overflow')
    def test_busy_private_error_and_corrupt_row_closed(self):
        with self.broker.ownership():
            with self.assertRaises(RuntimeFault) as caught:self.memory.save('preference','Synthetic')
        self.assertIsNone(caught.exception.__context__)
        with patch('imperium.local_user_memory.database',side_effect=RuntimeError('PRIVATE_CANARY')):
            with self.assertRaises(RuntimeFault) as caught:self.memory.read()
        self.assertNotIn('CANARY',repr(caught.exception));self.assertIsNone(caught.exception.__context__)
        self.memory.save('goal','Synthetic')
        with database(self.broker.task_path) as db:db.execute("UPDATE local_user_statements SET id='not-a-uuid'")
        with self.assertRaises(RuntimeFault):self.memory.read()

    def test_definite_refusals_and_current_text_forget_guard(self):
        for kind,text in [('role','x'),('goal','   '),('goal','\ud800')]:
            with self.assertRaisesRegex(RuntimeFault,'^local-memory-invalid-not-applied$'):self.memory.save(kind,text)
        saved=self.memory.save('goal','First');second=self.memory.save('preference','Second')
        self.assertEqual([r['text'] for r in self.memory.read()['records']],['First','Second'])
        row=saved['records'][0]
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-forget-not-applied$'):self.memory.forget(row['id'],saved['store_epoch'],'goal','Wrong')
        self.assertEqual(len(self.memory.read()['records']),2)
        self.memory.forget(row['id'],saved['store_epoch'],'goal','First')
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-forget-not-applied$'):self.memory.forget(row['id'],saved['store_epoch'],'goal','First')

class MemoryHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def test_tracked_goals_are_explicit_revision_checked_and_profile_local(self):
        from tempfile import TemporaryDirectory
        from imperium.broker import Broker

        listing = {"cmd": "tracked-goals-list"}
        self.post({"cmd": "local-memory-save", "kind": "goal", "text": "Untracked note"})
        self.assertEqual(self.post(listing)[1]["goals"], [])
        create = {"cmd": "tracked-goal-create", "title": "Finish synthetic report"}
        self.assertEqual(self.post(dict(create, account="synthetic"))[0], 400)
        self.assertEqual(self.post(dict(create, title="é" * 257))[1]["reason"], "tracked-goal-title")
        result = self.post(create)[1]
        goal, = result["goals"]
        self.assertEqual((goal["state"], goal["revision"]), ("active", 1))
        transition = {"cmd": "tracked-goal-transition", "id": goal["id"],
                      "epoch": result["epoch"], "revision": 1, "state": "paused"}
        self.assertEqual(self.post(transition)[1]["goals"][0]["state"], "paused")
        self.assertEqual(self.post(transition)[1]["reason"], "tracked-goal-stale")
        self.assertEqual(self.post(dict(transition, revision=2, state="completed"))[1]["reason"],
                         "tracked-goal-transition")
        self.assertEqual(self.post(dict(transition, revision=2, state="active"))[1]["goals"][0]["revision"], 3)
        self.assertEqual(self.post(dict(transition, revision=3, state="completed"))[1]["goals"][0]["state"],
                         "completed")
        second = self.post(dict(create, title="Cancel synthetic goal"))[1]["goals"][1]
        self.assertEqual(self.post(dict(transition, id=second["id"], state="cancelled"))[1]["goals"][1]["state"],
                         "cancelled")
        self.post({"cmd": "chat-clear"})
        self.assertEqual(self.post(listing)[1], Broker(self.server.broker.root).tracked_goals())
        with TemporaryDirectory() as separate:
            self.assertEqual(Broker(separate).tracked_goals()["goals"], [])
        self.assertEqual(self.predictor.requests, [])
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.server.broker.effects(), [])
        self.server.broker.quarantine_restore()
        self.assertEqual(self.post(listing)[1]["reason"], "restore-unconfirmed")

    def test_tracked_goal_criteria_are_editable_and_revision_bound(self):
        from imperium.broker import database

        create = {"cmd": "tracked-goal-create", "title": "Legacy goal"}
        created = self.post(create)[1]
        goal, = created["goals"]
        del goal["criteria"]
        del goal["target_date"]
        with database(self.server.broker.task_path) as db:
            db.execute("UPDATE meta SET value=? WHERE key='tracked_goals'", (json.dumps([goal]),))
        self.assertEqual(self.post({"cmd": "tracked-goals-list"})[1]["goals"], [goal])
        edit = {"cmd": "tracked-goal-criteria", "id": goal["id"], "epoch": created["epoch"],
                "revision": 1, "criteria": "Record the exact outcome"}
        self.assertEqual(self.post(dict(edit, criteria="é" * 257))[1]["reason"], "tracked-goal-criteria")
        self.assertEqual(self.post(dict(edit, criteria=True))[0], 400)
        self.assertEqual(self.post(edit)[1]["goals"][0]["criteria"], edit["criteria"])
        self.assertEqual(self.post(edit)[1]["reason"], "tracked-goal-stale")
        self.assertEqual(self.post(dict(edit, revision=2, criteria=""))[1]["goals"][0]["criteria"], "")
        transition = {"cmd": "tracked-goal-transition", "id": goal["id"], "epoch": created["epoch"],
                      "revision": 3, "state": "completed"}
        self.assertEqual(self.post(transition)[1]["goals"][0]["state"], "completed")
        self.assertEqual(self.post(dict(edit, revision=4))[1]["reason"], "tracked-goal-transition")
        created = self.post(dict(create, title="Another goal", criteria="Submit a report"))[1]
        self.assertEqual(created["goals"][1]["criteria"], "Submit a report")
        self.assertEqual(self.predictor.requests, [])

    def test_tracked_goal_target_date_is_calendar_valid_and_does_not_change_status(self):
        create = {"cmd": "tracked-goal-create", "title": "Synthetic dated goal"}
        for invalid in ("2030-02-29", "20300228", "2030-2-28", "0000-01-01"):
            self.assertEqual(self.post(dict(create, target_date=invalid))[1]["reason"],
                             "tracked-goal-target-date")
        result = self.post(dict(create, target_date="2000-02-29"))[1]
        goal, = result["goals"]
        self.assertEqual((goal["target_date"], goal["state"]), ("2000-02-29", "active"))
        update = {"cmd": "tracked-goal-details", "id": goal["id"], "epoch": result["epoch"],
                  "revision": 1, "criteria": "Record delivery", "target_date": "2032-02-29"}
        edited = self.post(update)[1]["goals"][0]
        self.assertEqual((edited["target_date"], edited["criteria"], edited["state"]),
                         ("2032-02-29", "Record delivery", "active"))
        self.assertEqual(self.post(update)[1]["reason"], "tracked-goal-stale")
        self.assertEqual(self.post(dict(update, revision=2, target_date=""))[1]["goals"][0]["target_date"], "")
        self.assertEqual(self.predictor.requests, [])

    def test_tracked_goal_milestones_count_explicit_progress_without_completing_goal(self):
        from imperium.broker import Broker

        result = self.post({"cmd": "tracked-goal-create", "title": "Synthetic project"})[1]
        goal, = result["goals"]
        selection = {"id": goal["id"], "epoch": result["epoch"], "revision": 1}
        add = {"cmd": "tracked-goal-milestone-add", **selection, "milestone_title": "Deliver draft"}
        self.assertEqual(self.post(dict(add, milestone_title=" "))[1]["reason"], "tracked-goal-milestone-title")
        goal = self.post(add)[1]["goals"][0]
        milestone, = goal["milestones"]
        self.assertFalse(milestone["done"])
        check = {"cmd": "tracked-goal-milestone-check", **selection, "revision": 2,
                 "milestone_id": milestone["id"], "done": True}
        self.assertEqual(self.post(dict(check, done=1))[0], 400)
        completed = self.post(check)[1]["goals"][0]
        self.assertTrue(completed["milestones"][0]["done"])
        self.assertEqual(completed["state"], "active")
        self.assertEqual(Broker(self.server.broker.root).tracked_goals()["goals"], [completed])
        self.assertEqual(self.post(check)[1]["reason"], "tracked-goal-stale")
        reopened = self.post(dict(check, revision=3, done=False))[1]["goals"][0]
        self.assertFalse(reopened["milestones"][0]["done"])
        transition = {"cmd": "tracked-goal-transition", **selection, "revision": 4, "state": "completed"}
        self.assertEqual(self.post(transition)[1]["goals"][0]["state"], "completed")
        self.assertEqual(self.post(dict(check, revision=5))[1]["reason"], "tracked-goal-transition")
        self.assertEqual(self.predictor.requests, [])

    def test_tracked_goal_milestone_can_be_renamed_and_removed_at_current_revision(self):
        result = self.post({"cmd": "tracked-goal-create", "title": "Synthetic project"})[1]
        goal, = result["goals"]
        selection = {"id": goal["id"], "epoch": result["epoch"]}
        add = {"cmd": "tracked-goal-milestone-add", **selection, "revision": 1, "milestone_title": "Draft"}
        added = self.post(add)[1]["goals"][0]
        milestone, = added["milestones"]
        target = {**selection, "milestone_id": milestone["id"]}
        check = {"cmd": "tracked-goal-milestone-check", **target, "revision": 2, "done": True}
        self.post(check)
        rename = {"cmd": "tracked-goal-milestone-rename", **target, "revision": 3,
                  "milestone_title": "Revised draft"}
        self.assertEqual(self.post(dict(rename, milestone_title=""))[1]["reason"], "tracked-goal-milestone-title")
        renamed = self.post(rename)[1]["goals"][0]
        self.assertEqual(renamed["milestones"], [dict(milestone, title="Revised draft", done=True)])
        remove = {"cmd": "tracked-goal-milestone-remove", **target, "revision": 3}
        self.assertEqual(self.post(remove)[1]["reason"], "tracked-goal-stale")
        removed = self.post(dict(remove, revision=4))[1]["goals"][0]
        self.assertEqual((removed["milestones"], removed["state"], removed["revision"]), ([], "active", 5))
        self.assertEqual(self.post(dict(remove, revision=5))[1]["reason"], "tracked-goal-stale")
        self.assertEqual(self.post({"cmd": "tracked-goals-list"})[1]["goals"], [removed])
        self.assertEqual(self.predictor.requests, [])

    def test_tracked_goal_dependencies_reject_cycles_and_gate_completion(self):
        for title in ("First", "Second", "Third"):
            result = self.post({"cmd": "tracked-goal-create", "title": title})[1]
        first, second, third = (goal["id"] for goal in result["goals"])
        scope = {"epoch": result["epoch"], "revision": 1}
        link = {"cmd": "tracked-goal-dependency", **scope, "id": second, "dependency_id": first, "linked": True}
        self.assertEqual(self.post(dict(link, dependency_id=second))[1]["reason"],
                         "tracked-goal-dependency-invalid")
        self.assertEqual(self.post(dict(link, dependency_id="unknown"))[1]["reason"],
                         "tracked-goal-dependency-invalid")
        self.assertEqual(self.post(link)[1]["goals"][1]["dependencies"], [first])
        self.assertEqual(self.post(link)[1]["reason"], "tracked-goal-stale")
        self.post(dict(link, id=third, dependency_id=second))
        self.assertEqual(self.post(dict(link, id=first, dependency_id=third))[1]["reason"],
                         "tracked-goal-dependency-invalid")
        complete = {"cmd": "tracked-goal-transition", **scope, "state": "completed"}
        self.assertEqual(self.post(dict(complete, id=second, revision=2))[1]["reason"],
                         "tracked-goal-prerequisites-incomplete")
        self.assertEqual(self.post(dict(complete, id=first))[1]["goals"][0]["state"], "completed")
        self.assertEqual(self.post(dict(complete, id=second, revision=2))[1]["goals"][1]["state"], "completed")
        self.assertEqual(self.post(dict(link, id=third, dependency_id=second, revision=2, linked=False))[1]
                         ["goals"][2]["dependencies"], [])
        self.assertEqual(self.post(dict(link, revision=3, linked=False))[1]["reason"], "tracked-goal-transition")
        self.assertEqual(self.predictor.requests, [])

    def test_professor_signoff_returns_only_current_explicit_preference(self):
        command = {'cmd': 'professor-email-signoff'}
        self.assertEqual(self.post(dict(command, account='synthetic'))[0], 400)
        for kind, text in [('goal', 'Professor email sign-off: Goal only'),
                           ('preference', 'Unrelated private preference'),
                           ('preference', 'Professor email sign-off: ' + 'é' * 41)]:
            self.post({'cmd': 'local-memory-save', 'kind': kind, 'text': text})
        self.assertEqual(self.post(command)[1], {'status': 'professor-signoff-missing'})
        text = 'Professor email sign-off: Best, Alex'
        saved = self.post({'cmd': 'local-memory-save', 'kind': 'preference', 'text': text})[1]
        row = next(row for row in saved['records'] if row['text'] == text)
        self.assertEqual(self.post(command)[1], {
            'status': 'professor-signoff', 'text': 'Best, Alex',
            'id': row['id'], 'store_epoch': saved['store_epoch'],
        })
        self.post({'cmd': 'local-memory-save', 'kind': 'preference',
                   'text': 'Professor email sign-off: Regards, Alex'})
        self.assertEqual(self.post(command)[1], {'status': 'professor-signoff-ambiguous'})
        review = self.post({"cmd": "professor-email-signoff-preferences"})[1]
        self.assertEqual(review["status"], "local-memory-list")
        self.assertEqual([item["text"] for item in review["records"]],
                         ["Professor email sign-off: Best, Alex", "Professor email sign-off: Regards, Alex"])
        self.assertEqual(review["records"][0], row)
        self.assertEqual(self.post({
            'cmd': 'local-memory-forget', 'selection_proof': row['selection_proof'],
            'id': row['id'], 'store_epoch': saved['store_epoch'], 'kind': 'preference', 'text': text,
        })[1]['status'], 'local-memory-forgotten')
        self.assertEqual(self.post(command)[1]['text'], 'Regards, Alex')
        self.assertEqual(self.predictor.requests, [])
        self.assertEqual(self.server.broker.effects(), [])

    def test_professor_signoff_correction_supersedes_only_the_reviewed_preference(self):
        lookup = {'cmd': 'professor-email-signoff'}
        self.post({'cmd': 'local-memory-save', 'kind': 'preference',
                   'text': 'Professor email sign-off: Old wording'})
        self.post({'cmd': 'local-memory-save', 'kind': 'goal', 'text': 'Unrelated goal'})
        old = self.post(lookup)[1]
        correction = dict(old, cmd='professor-email-signoff-correct', new_text='New wording')
        del correction['status']
        self.assertEqual(self.post(dict(correction, store_epoch=str(uuid.uuid4())))[1]['status'],
                         'professor-signoff-stale')
        self.assertEqual(self.post(dict(correction, new_text='first\nsecond'))[1]['status'], 'rejected')
        self.assertEqual(self.post(lookup)[1], old)
        self.assertEqual(self.post(correction)[1], {
            'status': 'professor-signoff-replaced', 'text': 'New wording',
        })
        new = self.post(lookup)[1]
        self.assertEqual(new['text'], 'New wording')
        self.assertNotEqual(new['id'], old['id'])
        self.assertEqual(self.post(correction)[1]['status'], 'professor-signoff-stale')
        rows = self.post({'cmd': 'local-memory-list'})[1]['records']
        self.assertEqual({row['text'] for row in rows}, {'Unrelated goal', 'Professor email sign-off: New wording'})
        self.assertEqual(self.predictor.requests, [])
        self.assertEqual(self.server.broker.effects(), [])

    def test_professor_correction_rechecks_uniqueness_inside_the_write_transaction(self):
        self.post({'cmd': 'local-memory-save', 'kind': 'preference',
                   'text': 'Professor email sign-off: Original'})
        old = self.post({'cmd': 'professor-email-signoff'})[1]
        correction = dict(old, cmd='professor-email-signoff-correct', new_text='Replacement')
        del correction['status']
        original_replace = LocalUserMemory.replace

        def insert_before_replace(memory, *args, **kwargs):
            memory.save('preference', 'Professor email sign-off: Concurrent')
            return original_replace(memory, *args, **kwargs)

        with patch.object(LocalUserMemory, 'replace', insert_before_replace):
            self.assertEqual(self.post(correction)[1]['status'], 'rejected')
        records = self.post({'cmd': 'local-memory-list'})[1]['records']
        self.assertEqual({row['text'] for row in records},
                         {'Professor email sign-off: Original', 'Professor email sign-off: Concurrent'})

    def test_closed_routes_ai_stopped_clear_persists_and_forget(self):
        for bad in [{'cmd':'local-memory-save','kind':'goal','text':'Synthetic','account':'private'},{'cmd':'local-memory-list','grant':True}]:self.assertEqual(self.post(bad)[0],400)
        saved=self.post({'cmd':'local-memory-save','kind':'goal','text':' Synthetic goal exact '})[1]
        self.assertEqual(saved['status'],'local-memory-saved');self.assertEqual(saved['records'][0]['text'],' Synthetic goal exact ')
        self.post({'cmd':'chat-clear'})
        self.assertEqual(self.post({'cmd':'local-memory-list'})[1]['records'],saved['records'])
        identifier=saved['records'][0]['id']
        self.assertEqual(self.post({'cmd':'local-memory-forget','selection_proof':saved['records'][0]['selection_proof'],'id':identifier,'store_epoch':str(uuid.uuid4()),'kind':'goal','text':' Synthetic goal exact '})[1]['status'],'rejected')
        out=self.post({'cmd':'local-memory-forget','selection_proof':saved['records'][0]['selection_proof'],'id':identifier,'store_epoch':saved['store_epoch'],'kind':'goal','text':' Synthetic goal exact '})[1]
        self.assertEqual(out['status'],'local-memory-forgotten');self.assertEqual(self.post({'cmd':'local-memory-list'})[1]['records'],[])
        self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])

from pathlib import Path
import subprocess,json
from tests.test_chat_start import _DRIVER
SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const id='00000000-0000-4000-8000-000000000001',epoch='00000000-0000-4000-8000-000000000002';
const retention='Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.';
const packet=(status,records=[],change='none',target=null)=>({status,profile:'local-user-statements-launch-v2',store_epoch:epoch,scope:'this-local-Imperium-state',authority:'caller-authored-context-only',world_truth:'not-verified',completion:'not-tracked',local_change:change,records,target_id:target,retention,model_use:false,external_effects:[]});
const row=(text=' Synthetic cafe\u0301 ')=>( {id,kind:'preference',text,selection_proof:'f'.repeat(64)} );
const saved=t=>packet('local-memory-saved',[row(t)],'saved');
const find=p=>walk(p.get('chat-transcript')).find(x=>x.textContent==='Forget this local statement'&&typeof x.listeners.click==='function');
async function send(p,text='remember preference: Synthetic cafe\u0301 '){p.get('chat-text').value=text;await p.run('sendChat({preventDefault(){}})');}
async function page(){const p=await boot();p.handlers['local-memory-save']=x=>saved(x.text);p.handlers['local-memory-list']=()=>packet('local-memory-list',[row()]);p.handlers['local-memory-forget']=()=>packet('local-memory-forgotten',[],'retrieval-excluded',id);return p;}
(async()=>{
 const out={};
 {const p=await page();await send(p);out.saved=p.get('chat-transcript').textContent;out.echo=p.calls.find(x=>x.cmd==='local-memory-save');const b=find(p);await b.listeners.click();await b.listeners.click();out.forgot=p.get('chat-transcript').textContent;out.commands=p.calls.map(x=>x.cmd);out.busy=p.run('chatBusy');}
 out.invalid=[];
 for(const text of ['remember preference:','remember preferences: SECRET_CANARY','remember goals: SECRET_CANARY','remember my goal: SECRET_CANARY','remember that my goal is SECRET_CANARY','please remember goal: SECRET_CANARY','remember goal : SECRET_CANARY','remember preference:\nSECRET_CANARY','remember goal:\u2028','remember goal:'+ 'é'.repeat(257),'remember goal:\ud800']){const p=await page();p.run('modelState="ready"');await send(p,text);out.invalid.push({commands:p.calls.map(x=>x.cmd),text:p.get('chat-transcript').textContent});}
 out.bad=[];
 for(const mutate of [v=>({...v,profile:"local-user-statements-v1"}),v=>({...v,records:[{...row(),selection_proof:["f".repeat(64)]}]}),v=>({...v,records:[{...row(),selection_proof:"F".repeat(64)}]}),v=>({...v,extra:true}),v=>({...v,model_use:true}),v=>({...v,scope:'verified-account'}),v=>({...v,external_effects:['sent']}),v=>({...v,records:[row('PRIVATE_CANARY')]}),v=>({...v,records:[{...row(),kind:'verified-contact'}]}),v=>({...v,store_epoch:'bad'})]){const p=await page();p.handlers['local-memory-save']=x=>mutate(saved(x.text));await send(p);out.bad.push({text:p.get('chat-transcript').textContent,button:!!find(p)});}
 out.stale=[];
 const actions={clear:p=>p.run('clearChat()'),stop:p=>p.run('stopModel()'),other:p=>send(p,'show local memory'),select:p=>p.run('selectAttachment({id:"00000000-0000-4000-8000-000000000004",filename:"synthetic.txt",kind:"text",eligible:true})')};
 for(const [name,action] of Object.entries(actions)){const p=await page();await send(p);const b=find(p);await action(p);const before=p.calls.length;await b.listeners.click();out.stale.push({name,extra:p.calls.length-before,disabled:b.disabled});}
 out.late=[];
 for(const name of ['clear','stop']){const p=await page(),d=deferred();p.handlers['local-memory-save']=()=>d.promise;const promise=send(p);await flush();await actions[name](p);d.resolve(saved(' Synthetic cafe\u0301 '));await promise;out.late.push({name,text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')});}
 {const p=await page();p.handlers['local-memory-save']=()=>{throw Error('PRIVATE_CANARY')};await send(p);out.unknown=p.get('chat-transcript').textContent;out.unknownCalls=p.calls.filter(x=>x.cmd==='local-memory-save').length;}
 {const p=await page();p.handlers['local-memory-save']=()=>({status:'rejected',reason:'local-memory-retention-limit'});await send(p);out.limit=p.get('chat-transcript').textContent;}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class MemoryDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=20)
        if r.returncode or not r.stdout:raise AssertionError(r.stderr)
        cls.v=json.loads(r.stdout)
    def test_actual_one_chat_save_forget_no_ai_exact_echo(self):
        v=self.v;self.assertIn('Saved your exact local statement.',v['saved']);self.assertEqual(v['echo'],{'cmd':'local-memory-save','kind':'preference','text':' Synthetic cafe\u0301 '})
        self.assertIn('not physical purge',v['forgot']);self.assertEqual(v['commands'],['model-status','local-memory-save','local-memory-forget']);self.assertFalse(v['busy'])
    def test_invalid_bad_late_stale_and_unknown_no_claim_or_retry(self):
        for item in self.v['invalid']:self.assertEqual(item['commands'],['model-status']);self.assertNotIn('SECRET_CANARY',item['text'])
        for item in self.v['bad']:self.assertNotIn('Saved your exact',item['text']);self.assertNotIn('PRIVATE_CANARY',item['text']);self.assertFalse(item['button'])
        for item in self.v['stale']:self.assertEqual((item['extra'],item['disabled']),(0,True),item['name'])
        for item in self.v['late']:self.assertNotIn('Saved your exact',item['text']);self.assertFalse(item['busy'])
        self.assertIn('outcome is unknown',self.v['unknown']);self.assertNotIn('PRIVATE_CANARY',self.v['unknown']);self.assertEqual(self.v['unknownCalls'],1)
        self.assertIn('100 retained-statement limit',self.v['limit']);self.assertNotIn('Saved your exact',self.v['limit'])
