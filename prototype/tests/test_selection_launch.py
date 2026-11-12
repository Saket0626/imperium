"""Real HTTP relaunch proofs; synthetic local context, no native adoption or model."""
import json,threading,unittest
from unittest.mock import patch
from tests import test_web_chat as helpers
from tests.test_local_work_exclusion_peer import FIXED
from imperium.web import create_server
from imperium.local_user_memory import LocalUserMemory


class SelectionLaunchTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def note(self,text='SYNTHETIC_CURRENT_NOTE'):
        saved=self.post(dict(cmd='local-memory-save',kind='goal',text=text))[1]
        row=saved['records'][0]
        return dict(id=row['id'],store_epoch=saved['store_epoch'],kind=row['kind'],text=row['text'],selection_proof=row['selection_proof'])
    def restart(self):
        self.server.shutdown();self.thread.join(3);self.server.server_close();self.assertFalse(self.thread.is_alive())
        with patch('imperium.web.LocalRuntime',return_value=self.predictor):self.server=create_server(self.temporary.name,0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def test_old_http_token_and_rebound_old_note_proof_both_refuse(self):
        fields=self.note();old_token=self.server.token
        old_plain=LocalUserMemory(self.server.broker).read()
        self.assertEqual(self.post(dict(cmd='local-memory-plan',**fields))[1]['status'],'local-memory-plan')
        self.restart()
        self.assertEqual(self.post(dict(cmd='local-memory-plan',**fields),token=old_token)[0],403)
        with patch.object(self.server.agent,'reviewed_plan') as planner:
            out=self.post(dict(cmd='local-memory-plan',**fields))[1]
            self.assertEqual(out['status'],'rejected');self.assertNotIn(fields['text'],json.dumps(out));planner.assert_not_called()
        self.assertEqual(LocalUserMemory(self.server.broker).read(),old_plain)
        fresh=self.post(dict(cmd='local-memory-list'))[1];row=fresh['records'][0]
        self.assertNotEqual(row['selection_proof'],fields['selection_proof'])
        fields.update(selection_proof=row['selection_proof'])
        self.assertEqual(self.post(dict(cmd='local-memory-plan',**fields))[1]['status'],'local-memory-plan')
        self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.agent._history,[])
    def test_wrong_note_fields_proof_and_missing_proof_never_reach_planner(self):
        fields=self.note()
        with patch.object(self.server.agent,'reviewed_plan') as planner:
            for change in [{'text':'DIFFERENT_NOTE'},{'kind':'preference'},{'selection_proof':'0'*64},{'selection_proof':'F'*64}]:
                self.assertEqual(self.post(dict(cmd='local-memory-plan',**dict(fields,**change)))[1]['status'],'rejected')
            missing=dict(fields);missing.pop('selection_proof');self.assertEqual(self.post(dict(cmd='local-memory-plan',**missing))[0],400)
            planner.assert_not_called()
    def test_old_replacement_and_forget_proofs_cannot_mutate_after_relaunch(self):
        fields=self.note();self.restart();before=LocalUserMemory(self.server.broker).read()
        for command,extra in [('local-memory-forget',{}),('local-memory-replace',{'new_text':'SHOULD_NOT_SAVE'})]:
            self.assertEqual(self.post(dict(cmd=command,**fields,**extra))[1]['status'],'rejected')
        self.assertEqual(LocalUserMemory(self.server.broker).read(),before)
    def test_saved_window_old_proof_and_wrong_domain_refuse_then_fresh_revoke(self):
        self.server.agent.clock=lambda:FIXED
        note=self.note();save=dict(note_id=note['id'],store_epoch=note['store_epoch'],kind=note['kind'],text=note['text'],selection_proof=note['selection_proof'],start='2030-12-03T14:00:00Z',end='2030-12-03T17:30:00Z')
        old=self.post(dict(cmd='planning-preference-save',**save))[1]['records'][0]
        self.restart();self.server.agent.clock=lambda:FIXED
        self.assertEqual(self.post(dict(cmd='planning-preference-revoke',**old))[1]['status'],'rejected')
        self.assertEqual(self.post(dict(cmd='planning-preference-save',**save))[1]['status'],'rejected')
        fresh=self.post(dict(cmd='planning-preference-list'))[1]['records'][0]
        self.assertNotEqual(fresh['selection_proof'],old['selection_proof'])
        note_now=self.post(dict(cmd='local-memory-list'))[1]['records'][0]
        wrong=dict(fresh,selection_proof=note_now['selection_proof'])
        self.assertEqual(self.post(dict(cmd='planning-preference-revoke',**wrong))[1]['status'],'rejected')
        self.assertEqual(self.post(dict(cmd='planning-preference-revoke',**fresh))[1]['status'],'planning-preference-revoked')
    def test_clear_preserves_launch_proof_for_a_new_explicit_request(self):
        fields=self.note();self.post(dict(cmd='chat-clear'))
        self.assertEqual(self.post(dict(cmd='local-memory-plan',**fields))[1]['status'],'local-memory-plan')
