"""Current-grant read-only tool dispatch; no real model, private data or actions."""
import json
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timezone
from unittest import mock

from imperium.agent_session import AgentSession
from imperium.broker import Broker
from imperium.conversation_export import RetainedConversations
from imperium.local_model import FixtureCompletion
from imperium.personal_context import PersonalContext
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tests.test_reviewed_controls import HUMAN


class Runtime:
    def __init__(self, value):
        self.value=value
        self.prompts=[]
    def complete(self,prompt,**kwargs):
        self.prompts.append(prompt)
        value=self.value() if callable(self.value) else self.value
        return FixtureCompletion(value if type(value) is str else json.dumps(value),.01)


class AgentSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='imperium-agent-')
        self.broker=Broker(self.tmp.name)
        self.runtime=Runtime({'tool':'none','reply':'Hello.'})
        self.agent=AgentSession(self.broker,self.runtime,lambda:datetime(2030,12,3,14,tzinfo=timezone.utc))
    def tearDown(self):
        self.agent.close();self.tmp.cleanup()
    def select(self,tool):
        self.runtime.value={'tool':tool,'arguments':{}}
    def admit(self):
        self.broker.grant('course','source-fixture')
        quote='SYNTHETIC_SOURCE_CANARY: essay due December 3.'
        self.broker.register_source('fixture:agent',quote.encode(),'v1','course')
        s=self.broker.source_snapshot('fixture:agent')
        citation=dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,
            grant_generation=s.generation,start=0,end=len(s.content),offset_basis='utf8-bytes')
        identity=str(uuid.uuid4())
        ReviewedObligations(self.broker).admit(identity,citation,quote,dict(HUMAN))
        return identity,quote
    def test_save_requires_current_explicitly_reviewed_plain_exchange(self):
        store = RetainedConversations(self.broker)
        token = self.agent.answer('Synthetic question')['save_token']
        self.assertEqual(store.list_saved()[1], [])
        with self.assertRaisesRegex(RuntimeFault, 'chat-save-unavailable'):
            self.agent.save_reviewed_turn(token, False)
        with self.assertRaisesRegex(RuntimeFault, 'chat-save-unavailable'):
            self.agent.save_reviewed_turn(token, True)
        first = self.agent.preview_chat_save(token)['messages']
        self.assertEqual(self.agent.save_reviewed_turn(token, True)['save_kind'], 'retained')
        self.assertEqual(self.agent.save_reviewed_turn(token, True)['save_kind'], 'already-retained')
        epoch, entries, _ = store.list_saved('synthetic question')
        self.assertEqual(len(entries), 1)
        row = entries[0]
        saved = store.read(row['source_id'], expected_epoch=epoch, expected_digest=row['digest'])
        self.assertEqual([(msg['role'], msg['text']) for msg in saved['messages']],
                         [('user', 'Synthetic question'), ('assistant', 'Hello.')])

        next_token = self.agent.answer('Second question')['save_token']
        preview = self.agent.preview_chat_save(next_token)['messages']
        self.assertEqual(preview[:2], first)
        self.assertEqual(preview[2:], [{'role':'user', 'text':'Second question'},
                                       {'role':'assistant', 'text':'Hello.'}])
        with self.assertRaisesRegex(RuntimeFault, 'chat-save-unavailable'):
            self.agent.save_reviewed_turn(token, True)
        self.assertEqual(self.agent.save_reviewed_turn(next_token, True)['save_kind'], 'extended')
        epoch, rows, _ = store.list_saved('second question')
        extended, = rows
        self.assertEqual(extended['source_id'], row['source_id'])
        self.assertEqual([item['text'] for item in store.read(extended['source_id'], expected_epoch=epoch,
                         expected_digest=extended['digest'])['messages']],
                         ['Synthetic question', 'Hello.', 'Second question', 'Hello.'])

        self.select('capabilities')
        self.assertNotIn('save_token', self.agent.answer('What can you do?'))
        with self.assertRaisesRegex(RuntimeFault, 'chat-save-unavailable'):
            self.agent.save_reviewed_turn(token, True)
        self.runtime.value = {'tool': 'none', 'reply': 'Another reply.'}
        pending = self.agent.answer('An unsaved turn')['save_token']
        self.assertEqual(len(self.agent.preview_chat_save(pending)['messages']), 2)
        self.agent.clear()
        with self.assertRaisesRegex(RuntimeFault, 'chat-save-unavailable'):
            self.agent.save_reviewed_turn(pending, True)
        self.assertEqual(len(store.list_saved()[1]), 1)

    def test_closed_selection_and_no_grants_or_effects(self):
        result=self.agent.answer('Hello')
        self.assertEqual(result['reply'],'Hello.')
        self.assertEqual(result['effects'],[])
        for value in [dict(tool='shell',arguments={}),dict(tool='capabilities',arguments={'grant':'x'}),
                      dict(tool='none',reply='x',extra=1),'{}','{"tool":"none","tool":"capabilities","reply":"x"}']:
            self.runtime.value=value
            with self.assertRaisesRegex(RuntimeFault,'agent-selection-format'):self.agent.answer('Try')
        count=len(self.runtime.prompts)
        for text in ['', 'x'*1025, '\ud800', 'a\x00b']:
            with self.assertRaisesRegex(RuntimeFault,'chat-text'):self.agent.answer(text)
        self.assertEqual(len(self.runtime.prompts),count)
        self.assertEqual(self.broker.inspect_state()['grants'],[])
        self.assertEqual(self.broker.effects(),[])
    def test_capabilities_reports_missing_execution_without_model_free_prose(self):
        self.select('capabilities');r=self.agent.answer('Open DoorDash')
        self.assertIn('cannot yet open',r['reply'])
        self.assertEqual(r['authority'],'read-only-tools')
        self.assertEqual(r['effects'],[])
    def test_reviewed_quotes_do_not_survive_in_model_history_or_revocation(self):
        identity,quote=self.admit();self.select('context.reviewed')
        self.assertIn(quote,self.agent.answer('What do I have due?')['reply'])
        self.assertNotIn(quote,str(self.agent._history))
        self.runtime.value={'tool':'none','reply':'Hello again.'}
        self.agent.answer('Hello again')
        self.assertNotIn(quote,self.runtime.prompts[-1])
        self.broker.revoke('course');self.select('context.reviewed')
        result=self.agent.answer('Read my obligations')
        self.assertNotIn(quote,str(result))
        self.assertEqual(result['data']['rows'],[])
        self.assertEqual(result['data']['omitted'][0]['id'],identity)
        self.assertEqual(self.broker.effects(),[])
    def test_day_uses_host_window_and_current_human_rows_only(self):
        identity,_=self.admit();self.select('day.reviewed')
        r=self.agent.answer('Organize my day')
        block=r['data']['proposal']['blocks'][0]
        self.assertEqual(block['id'],identity)
        self.assertEqual(block['start'],'2030-12-03T14:00:00Z')
        self.assertEqual(block['end'],'2030-12-03T15:00:00Z')
        self.assertIn('not your complete personal day',r['reply'])
        self.assertEqual(r['effects'],[])
        self.assertEqual(self.broker.effects(),[])
    def test_empty_day_is_missing_context_not_no_obligations(self):
        self.select('day.reviewed');r=self.agent.answer('Organize my day')
        self.assertIn('not invented a schedule',r['reply'])
        self.assertNotIn('feasible_for_selected_reviewed_inputs',r['data'])
    def test_source_and_profile_changes_before_publication_exclude_content(self):
        _,quote=self.admit();self.select('context.reviewed')
        original=self.agent._execute
        def changing(tool):
            result=original(tool);self.broker.revoke('course');return result
        with mock.patch.object(self.agent,'_execute',side_effect=changing):
            with self.assertRaisesRegex(RuntimeFault,'agent-context-changed'):self.agent.answer('Read context')
        self.assertEqual(self.agent._history,[])
        self.broker.grant('profile','profile-fixture')
        context=PersonalContext(self.broker)
        row=context.author('synthetic.invalid','demo','profile','goal','Applications','SYNTHETIC_PROFILE_CANARY')
        self.select('profile.read')
        def forgotten(tool):
            result=original(tool);context.forget('synthetic.invalid','demo',row['id']);return result
        with mock.patch.object(self.agent,'_execute',side_effect=forgotten):
            with self.assertRaisesRegex(Exception,'profile changed'):self.agent.answer('My goals?')
        self.assertEqual(self.agent._history,[])
        self.assertNotIn(quote,str(self.agent._history))
    def test_profile_scope_goals_and_redacted_history(self):
        self.broker.grant('profile','profile-fixture')
        c=PersonalContext(self.broker)
        c.author('synthetic.invalid','demo','profile','goal','Apply','CANARY_GOAL_NOT_COMPLETION')
        self.select('profile.read');r=self.agent.answer('What goals did I save?')
        self.assertIn('completion not tracked',r['reply'])
        self.assertIn('CANARY_GOAL',r['reply'])
        self.assertNotIn('CANARY_GOAL',str(self.agent._history))
        self.assertEqual(r['data']['scope'],'synthetic.invalid/demo')
    def test_clear_close_and_model_errors_do_not_publish(self):
        def clear_then_reply():
            self.agent.clear();return {'tool':'context.reviewed','arguments':{}}
        self.runtime.value=clear_then_reply
        with self.assertRaisesRegex(RuntimeFault,'conversation-cleared'):self.agent.answer('Read context')
        def private_error():raise ValueError('PRIVATE_ERROR_SENTINEL')
        self.runtime.value=private_error
        with self.assertRaisesRegex(RuntimeFault,'agent-model-unavailable'):self.agent.answer('Hello')
        self.agent.close();count=len(self.runtime.prompts)
        with self.assertRaisesRegex(RuntimeFault,'agent-closed'):self.agent.answer('Hello')
        self.assertEqual(len(self.runtime.prompts),count)
        self.assertEqual(self.agent._history,[])
    def test_serial_request_and_clear_during_model_call(self):
        entered,release=threading.Event(),threading.Event();failures=[]
        def wait():
            entered.set();self.assertTrue(release.wait(3));return {'tool':'capabilities','arguments':{}}
        self.runtime.value=wait
        def run():
            try:self.agent.answer('Abilities?')
            except Exception as e:failures.append(str(e))
        t=threading.Thread(target=run);t.start();self.assertTrue(entered.wait(3))
        try:
            with self.assertRaisesRegex(RuntimeFault,'chat-busy'):self.agent.answer('Hello')
            self.agent.clear()
        finally:release.set();t.join(3)
        self.assertFalse(t.is_alive());self.assertEqual(failures,['conversation-cleared'])

    def test_changed_source_on_tool_error_and_oversize_do_not_publish(self):
        self.admit();self.select('day.reviewed')
        def failed_plan(*args):
            self.broker.revoke('course')
            return {'PRIVATE_FORMAT_ERROR':True}
        with mock.patch.object(ReviewedObligations,'propose',side_effect=failed_plan):
            with self.assertRaisesRegex(RuntimeFault,'agent-context-changed'):self.agent.answer('Plan my day')
        self.assertEqual(self.agent._history,[])
        self.select('capabilities')
        checked=[]
        with mock.patch.object(self.agent,'_execute',return_value=('x'*24001,{},lambda:checked.append(True))):
            with self.assertRaisesRegex(RuntimeFault,'agent-context-too-large'):self.agent.answer('Tools?')
        self.assertEqual(checked,[True])
        self.assertEqual(self.agent._history,[])

    def test_close_after_model_return_prevents_tool_dispatch(self):
        def returned():
            self.agent.close()
            return {'tool':'context.reviewed','arguments':{}}
        self.runtime.value=returned
        with mock.patch.object(self.agent,'_execute') as execute:
            with self.assertRaisesRegex(RuntimeFault,'agent-closed'):self.agent.answer('My context')
        execute.assert_not_called()

    def test_inactive_profile_is_distinct_and_empty_grant_change_is_rechecked(self):
        self.select('profile.read')
        self.assertEqual(self.agent.answer('My preferences')['data']['access'],'no-active-bound-grant')
        self.broker.grant('profile','profile-fixture')
        c=PersonalContext(self.broker)
        c.author('synthetic.invalid','demo','profile','preference','Future','FUTURE_CANARY',valid_from='2030-12-05')
        result=self.agent.answer('My preferences')
        self.assertEqual(result['data']['rows'],[])
        self.assertEqual(result['data']['access'],'active-bound-grant')
        original=self.agent._execute
        def revoke(tool):
            result=original(tool);self.broker.revoke('profile');return result
        with mock.patch.object(self.agent,'_execute',side_effect=revoke):
            with self.assertRaisesRegex(Exception,'profile changed'):self.agent.answer('My preferences')
