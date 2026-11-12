"""Exact Canvas selection in the existing local day allocator."""
from datetime import datetime, timezone
import json
from unittest.mock import patch

from imperium.agent_session import AgentSession
from imperium.native_web import CanvasControlFault
from imperium.reviewed_obligations import ReviewedObligations
from tests import test_canvas_tutoring_channel
from tests.test_local_work_exclusion_peer import HUMAN, admit
import unittest


class CanvasMainDayTests(unittest.TestCase):
    def setUp(self):
        fixture = test_canvas_tutoring_channel.TutoringChannelTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.fixture = fixture
        self.channel = fixture.channel
        self.agent = AgentSession(fixture.broker, fixture.runtime,
                                  clock=lambda: datetime(2030,12,3,12,0,tzinfo=timezone.utc))
        self.addCleanup(self.agent.close)
        fixture.service._planning_agent = self.agent
        self.account = {key:fixture.fields[key] for key in ('generation','user_id','connection_id')}
        original = fixture.transport

        def dated_transport(*args):
            status, mime, redirect, raw = original(*args)
            return status, mime, redirect, json.dumps(dict(json.loads(raw),
                due_at='2030-12-03T16:00:00Z')).encode()

        with patch.object(fixture, 'transport', dated_transport):
            self.target = self.save('1'*32)
            self.save('2'*32)
        fixed = dict(HUMAN, title='Fixed reviewed meeting', role='fixed-event', earliest=None, deadline=None,
                     start='2030-12-03T13:00:00Z', end='2030-12-03T14:00:00Z', minutes=None)
        with patch('tests.test_local_work_exclusion_peer.HUMAN', fixed):
            admit(fixture.broker)

    def save(self, ticket):
        fixture = self.fixture
        with fixture.client(fixture.transport):
            read = dict(fixture.fields, ticket=ticket, confirm_planning_preview=True)
            read.pop('confirm_local_tutoring')
            preview = self.channel.request('tutor', **read)
            self.channel.request('assignment-retention-confirm', **self.account, course_id='82',
                                 assignment_id='11', ticket=ticket, resource_sha256=preview['resource_sha256'],
                                 confirm_retention=True)
        exact = dict(self.account, ticket=ticket, resource_sha256=preview['resource_sha256'])
        human = dict(HUMAN, title='Chosen Canvas work' if ticket.startswith('1') else 'Other saved work',
                     earliest='2030-12-03T12:30:00Z', deadline='2030-12-03T16:00:00Z',
                     minutes=90, work_key=None)
        result = self.channel.request('assignment-local-plan', **exact, expected_revision=0,
                                      planning_review_id='a'*32, human=human, confirm_planning=True)
        self.assertTrue(result['schedule_eligible'])
        return exact

    def day(self, **changes):
        request = dict(self.target, expected_revision=1, confirm_day_plan=True)
        request.update(changes)
        return self.channel.request('assignment-local-day', **request)

    def test_native_reminder_route_requires_exact_review_and_confirmation(self):
        target = dict(self.target, expected_revision=1)
        self.fixture.broker.clock = lambda: datetime(2030, 12, 2, 12, tzinfo=timezone.utc).timestamp()
        operation = 'assignment-local-reminder'
        fields = dict(action='save', day='2030-12-03', zone='America/Chicago', confirm_reminder=True)
        with self.assertRaises((ValueError, CanvasControlFault)):
            self.channel.request(operation, **target, **dict(fields, confirm_reminder=False))
        with self.assertRaises(CanvasControlFault):
            self.channel.request(operation, **dict(target, expected_revision=0), **fields)
        count = len(self.fixture.reads)
        saved = self.channel.request(operation, **target, **fields)
        self.assertEqual(saved['reminder'], dict(day=fields['day'], zone=fields['zone']))
        self.assertEqual(self.channel.request(operation, **target, action='read'), saved)
        self.assertIsNone(self.channel.request(operation, **target,
                                               action='remove', confirm_reminder=True)['reminder'])
        self.assertEqual(len(self.fixture.reads), count)

    def test_calendar_receipt_is_one_use_bound_to_the_current_review_and_chat(self):
        from imperium.google_calendar import primary_event_candidates
        from unittest.mock import Mock

        start = '2030-12-03T12:00:00Z'
        end = '2030-12-04T12:00:00Z'
        busy = dict(start='2030-12-03T12:30:00Z', end='2030-12-03T16:00:00Z')
        payload = dict(kind='calendar#events', timeZone='America/Chicago', items=[
            dict(id='synthetic-busy', summary='Calendar title', start={'dateTime':busy['start']},
                 end={'dateTime':busy['end']})])
        calendar = Mock()
        identity = dict(generation=2, subject='synthetic-calendar-account', phase='connected')
        calendar.status.side_effect = lambda: dict(identity)
        calendar.read_primary.side_effect = lambda left,right,**_: primary_event_candidates(payload,left,right)
        self.fixture.service._calendar = calendar

        def review():
            return self.channel.request('calendar-read-primary',generation=2,human_confirmed=True,
                                        start=start,end=end)

        first = review()['calendar_receipt']
        second = review()['calendar_receipt']
        with self.assertRaises(CanvasControlFault):
            self.day(work_exclusion=busy,calendar_receipt=first)
        plan = self.day(work_exclusion=busy,calendar_receipt=second)['day_plan']
        self.assertEqual(plan['work_exclusion'],busy)
        self.assertEqual([b['kind'] for b in plan['blocks']],['fixed'])
        self.assertEqual(plan['remaining_minutes'],90)
        for private in ('Calendar title','synthetic-busy',second,identity['subject']):
            self.assertNotIn(private,repr(plan))
        with self.assertRaises(CanvasControlFault):
            self.day(work_exclusion=busy,calendar_receipt=second)
        self.assertEqual(calendar.read_primary.call_count,2)

        third = review()['calendar_receipt']
        self.agent.clear()
        with self.assertRaises(CanvasControlFault):
            self.day(work_exclusion=busy,calendar_receipt=third)

        fourth = review()['calendar_receipt']
        identity['generation'] = 3
        with self.assertRaises(CanvasControlFault):
            self.day(work_exclusion=busy,calendar_receipt=fourth)
        identity['generation'] = 2
        fifth = review()['calendar_receipt']
        with self.assertRaises(CanvasControlFault):
            self.day(work_exclusion=dict(busy,end='2030-12-03T15:00:00Z'),calendar_receipt=fifth)
        payload['nextPageToken'] = 'synthetic'
        self.assertNotIn('calendar_receipt',review())
        del payload['nextPageToken']
        project = calendar.read_primary.side_effect

        def read_while_chat_is_cleared(left, right, **fields):
            self.agent.clear()
            return project(left, right, **fields)

        calendar.read_primary.side_effect = read_while_chat_is_cleared
        late = review()
        self.assertTrue(late['usable_complete'])
        self.assertNotIn('calendar_receipt', late)
        self.assertIsNone(self.fixture.service._calendar_plan_review)

    def test_proposal_includes_only_selected_canvas_review_and_preserves_fixed_time(self):
        result = self.day()
        self.assertEqual(result['revision'], 1)
        self.assertEqual(result['day_plan']['remaining_minutes'], 0)
        self.assertEqual([(b['start'],b['end'],b['title'],b['selected_canvas'])
                          for b in result['day_plan']['blocks']], [
            ('2030-12-03T12:30:00Z','2030-12-03T13:00:00Z','Chosen Canvas work',True),
            ('2030-12-03T13:00:00Z','2030-12-03T14:00:00Z','Fixed reviewed meeting',False),
            ('2030-12-03T14:00:00Z','2030-12-03T15:00:00Z','Chosen Canvas work',True),
        ])
        self.assertEqual(len(self.fixture.reads), 4)
        self.assertFalse(self.fixture.model_calls)

    def test_notices_explain_expired_canvas_work_and_unresolved_local_review(self):
        from datetime import timedelta
        from imperium.broker import Broker
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as path:
            broker = Broker(path)
            with patch('tests.test_local_work_exclusion_peer.HUMAN',
                       dict(HUMAN, title='Local review', applicability='unknown')):
                admit(broker)
            now = datetime(2030,12,3,12,tzinfo=timezone.utc)
            agent = AgentSession(broker, None, clock=lambda:now)
            work = dict(id='exact-canvas', title='Selected assignment', minutes=45,
                        earliest=now-timedelta(hours=2), deadline=now-timedelta(hours=1),
                        priority=10, state='open')
            proposal = agent.canvas_day_proposal(lambda:{'work':[work],'hard':[]})
            self.assertEqual(proposal['notices'], [
                dict(title='Selected assignment',reason='deadline-passed',minutes=45,selected_canvas=True),
                dict(title='Local review',reason='applicability-unknown',minutes=None,selected_canvas=False),
            ])
            self.assertEqual(proposal['remaining_minutes'],45)
            self.assertNotIn('exact-canvas',str(proposal))

    def test_notices_preserve_conflict_reason_and_do_not_disclose_revoked_titles(self):
        from uuid import uuid4

        broker = self.fixture.broker
        reviewed = ReviewedObligations(broker)
        for index, (title, deadline) in enumerate((
            ('First local claim','2030-12-03T16:00:00Z'),
            ('Second local claim','2030-12-03T18:00:00Z'),
            ('Withdrawn source title','2030-12-03T18:00:00Z'),
        )):
            source_id = f'fixture:notice-{index}'
            broker.grant(source_id,'source-fixture')
            broker.register_source(source_id,title.encode(),'v1',source_id)
            source = broker.source_snapshot(source_id)
            citation = dict(source_id=source_id,revision=source.revision,sha256=source.sha256,
                            grant_generation=source.generation,start=0,end=len(source.content),
                            offset_basis='utf8-bytes')
            reviewed.admit(str(uuid4()),citation,title,dict(HUMAN,title=title,deadline=deadline))
        broker.revoke('fixture:notice-2')
        plan = self.day()['day_plan']
        self.assertEqual(plan['unavailable_inputs'],1)
        self.assertNotIn('Withdrawn source title',str(plan))
        self.assertEqual([(row['title'],row['reason']) for row in plan['notices']],
                         [('First local claim','different-human-times'),('Second local claim','different-human-times')])

    def test_capacity_explanation_separates_fixed_time_from_competing_work(self):
        from uuid import uuid4

        broker = self.fixture.broker
        source_id = 'fixture:competing-work'
        title = 'Earlier reviewed work'
        broker.grant(source_id,'source-fixture')
        broker.register_source(source_id,title.encode(),'v1',source_id)
        source = broker.source_snapshot(source_id)
        citation = dict(source_id=source_id,revision=source.revision,sha256=source.sha256,
                        grant_generation=source.generation,start=0,end=len(source.content),offset_basis='utf8-bytes')
        work = dict(HUMAN,title=title,earliest='2030-12-03T14:00:00Z',deadline='2030-12-03T14:40:00Z',
                    minutes=40,work_key=None)
        ReviewedObligations(broker).admit(str(uuid4()),citation,title,work)
        before = (broker.task_path.read_bytes(),broker.provider_path.read_bytes())
        exclusion = dict(start='2030-12-03T14:40:00Z',end='2030-12-03T16:00:00Z')
        plan = self.day(work_exclusion=exclusion)['day_plan']
        self.assertEqual((plan['assignment_minutes'],plan['assignment_room'],plan['remaining_minutes']),
                         (90,70,60))
        self.assertEqual(plan['notices'][0],dict(title='Chosen Canvas work',reason='capacity',
                                                 minutes=60,selected_canvas=True))
        self.assertEqual((broker.task_path.read_bytes(),broker.provider_path.read_bytes()),before)

    def test_withdrawal_during_capacity_check_discards_the_result(self):
        from imperium import day_plan

        allocate = day_plan.propose_day_with_exclusion
        calls = []
        def withdraw_on_comparison(*args):
            result = allocate(*args)
            calls.append(result)
            if len(calls)==2:
                self.fixture.service._assignment_store.withdraw_planning(
                    self.target['ticket'], expected_revision=1,
                    expected_connection=self.account['connection_id'],
                    expected_generation=self.account['generation'],
                    resource_sha256=self.target['resource_sha256'])
            return result

        exclusion = dict(start='2030-12-03T12:30:00Z',end='2030-12-03T16:00:00Z')
        with patch('imperium.day_plan.propose_day_with_exclusion',withdraw_on_comparison), \
                self.assertRaises(CanvasControlFault):
            self.day(work_exclusion=exclusion)
        self.assertEqual(len(calls),2)

    def test_refuses_unconfirmed_stale_and_withdrawn_selection(self):
        for fields in ({'confirm_day_plan':False}, {'expected_revision':0},
                       {'user_id':'43'}, {'resource_sha256':'0'*64}):
            with self.subTest(fields=fields), self.assertRaises(CanvasControlFault):
                self.day(**fields)
        self.channel.request('assignment-local-withdraw', **self.target, expected_revision=1,
                             confirm_withdrawal=True)
        with self.assertRaises(CanvasControlFault):
            self.day(expected_revision=2)
        self.assertEqual(len(self.fixture.reads), 4)

    def test_legacy_local_review_stays_readable_without_schema_migration(self):
        from imperium.broker import database

        with database(self.fixture.broker.task_path) as db:
            db.execute('DROP TABLE reviewed_canvas_context')
            db.execute('DROP TABLE reviewed_projection_context')
            db.execute('DROP INDEX reviewed_canvas_key')
            db.execute('DROP INDEX reviewed_projection_key')
            # Recreate the original columns without requiring SQLite DROP COLUMN support.
            db.execute('ALTER TABLE reviewed_obligations RENAME TO reviewed_current')
            db.execute("""CREATE TABLE reviewed_obligations AS SELECT
                id,source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,human,forgotten
                FROM reviewed_current""")
            db.execute('DROP TABLE reviewed_current')
        before = self.fixture.broker.task_path.read_bytes()
        result = self.day()['day_plan']
        self.assertIn('Fixed reviewed meeting', [block['title'] for block in result['blocks']])
        self.assertEqual(self.fixture.broker.task_path.read_bytes(), before)

    def test_time_only_exclusion_preserves_fixed_commitment_and_ordinary_plan(self):
        window = dict(start='2030-12-03T12:45:00Z', end='2030-12-03T14:30:00Z')
        baseline = self.day()['day_plan']
        changed = self.day(work_exclusion=window)['day_plan']
        self.assertEqual(changed['work_exclusion'], window)
        self.assertEqual(changed['remaining_minutes'], 0)
        self.assertEqual([(b['start'],b['end'],b['kind']) for b in changed['blocks']], [
            ('2030-12-03T12:30:00Z','2030-12-03T12:45:00Z','work'),
            ('2030-12-03T13:00:00Z','2030-12-03T14:00:00Z','fixed'),
            ('2030-12-03T14:30:00Z','2030-12-03T15:45:00Z','work'),
        ])
        for invalid in (dict(window, start='2030-12-03T11:30:00Z'), dict(window, calendar_event='untrusted')):
            with self.assertRaises(CanvasControlFault):
                self.day(work_exclusion=invalid)
        self.assertEqual(self.day()['day_plan'], baseline)
        self.assertEqual(len(self.fixture.reads), 4)
        self.assertFalse(self.fixture.model_calls)

    def test_clear_discards_a_calculated_proposal(self):
        from imperium import day_plan
        original = day_plan.propose_day

        def clear(*args):
            result = original(*args)
            self.agent.clear()
            return result

        with patch('imperium.day_plan.propose_day', clear), self.assertRaises(CanvasControlFault):
            self.day()
        self.assertTrue(self.day()['day_plan']['blocks'])

    def test_changed_local_review_discards_the_proposal(self):
        from imperium import day_plan
        inspect = ReviewedObligations(self.fixture.broker).inspect()
        review_id = inspect['items'][0]['id']
        original = day_plan.propose_day

        def change(*args):
            proposal = original(*args)
            ReviewedObligations(self.fixture.broker).forget(review_id)
            return proposal

        with patch('imperium.day_plan.propose_day', change), self.assertRaises(CanvasControlFault):
            self.day()
        self.assertFalse(self.fixture.model_calls)


class CanvasDayReadOnlyTests(unittest.TestCase):
    def test_empty_reviewed_store_stays_byte_identical(self):
        from tempfile import TemporaryDirectory
        from imperium.broker import Broker

        with TemporaryDirectory() as directory:
            broker = Broker(directory)
            now = datetime(2030,12,3,12,0,tzinfo=timezone.utc)
            deadline = datetime(2030,12,3,13,0,tzinfo=timezone.utc)
            agent = AgentSession(broker, None, clock=lambda:now)
            record = {'hard':[], 'work':[dict(id='synthetic', title='Canvas work', minutes=30,
                                             earliest=now, deadline=deadline, priority=10, state='open')]}
            before = broker.task_path.read_bytes()
            self.assertEqual(agent.canvas_day_proposal(lambda:record)['remaining_minutes'], 0)
            self.assertEqual(broker.task_path.read_bytes(), before)


class CanvasDayChatTests(unittest.TestCase):
    def test_explicit_selection_and_current_receipt_in_chat(self):
        import json
        from pathlib import Path
        import subprocess
        from tests.test_chat_start import _DRIVER

        path = Path(__file__).resolve().parents[1] / 'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const outcomes={};
 for(const mode of ["approved","declined","stale","retired","ineligible","exclusion","exclusion-overlap","malformed-notice","grouped","grouped-mismatch","grouped-private","revisit"]){
  const requests=[], held=deferred(), grouped=mode.startsWith("grouped");
  const page=await boot({messageHandlers:{canvasAssignment:{postMessage:q=>{
   requests.push(q);
   if(q.cancel)return null;
   if(q.canvas_action)return {profile:"canvas-saved-assignments-v1",origin:"https://school.example.test",
     next_ticket:null,items:[{ticket:"a".repeat(32),title:"Synthetic assignment",course_id:"82",assignment_id:"11",
       due_state:"null",due_at:null,planning_reviewed:true,planning_summary:{earliest:"2030-12-03T12:30:00Z",
         deadline:"2030-12-03T16:00:00Z",minutes:45,schedule_eligible:mode!=="ineligible"}}]};
   if(mode==="declined")return null;
   if(mode==="retired")return held.promise;
   return {profile:"canvas-saved-assignment-day-v1",ticket:q.saved_assignment_ticket,
      plan:{start:"2030-12-03T12:00:00Z",end:"2030-12-04T12:00:00Z",omitted_blocks:0,
        assignment_minutes:mode==="stale"?44:45,remaining_minutes:15,needs_review:true,assignment_room:40,omitted_notices:grouped?3:0,unavailable_inputs:0,
        other_notice_counts:grouped?{[mode==="grouped-private"?"hidden-personal-title":"applicability-unknown"]:mode==="grouped-mismatch"?2:3}:{},
        notices:[{title:"Selected work",reason:mode==="malformed-notice"?"other-account":"capacity",minutes:15,selected_canvas:true},
          ...(grouped?Array.from({length:5},()=>({title:"Visible local issue",reason:"minutes-unknown",minutes:null,selected_canvas:false})):[])],
        blocks:[{title:"Selected work",start:mode==="exclusion"?"2030-12-03T15:00:00Z":"2030-12-03T12:30:00Z",
          end:mode==="exclusion"?"2030-12-03T15:30:00Z":"2030-12-03T13:00:00Z",kind:"work",selected_canvas:true}],
        ...(q.work_exclusion?{work_exclusion:q.work_exclusion}:{})}};
  }}}},"canvas");
  const transcript=page.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  page.get("chat-text").value="Show saved Canvas assignments";
  await page.run("sendChat({preventDefault(){}})");
  const before=requests.length;
  const find=label=>walk(transcript).find(n=>n.listeners.click && n.textContent===label);
  let button=find("Review for my day");
  if(mode.startsWith("exclusion")){
   await find("Review a time to keep free").listeners.click();
   const start=walk(transcript).find(n=>n.placeholder==="2030-12-03T14:00:00Z");
   const end=walk(transcript).find(n=>n.placeholder==="2030-12-03T15:00:00Z");
   start.value="2030-12-03T12:00:00Z";end.value="2030-12-03T15:00:00Z";
   button=find("Review day proposal and time window");
  }
  if(button){
   await button.listeners.click();await flush();
   if(mode==="retired"){
     await page.run("clearChat()");
     held.resolve({profile:"canvas-saved-assignment-day-v1",ticket:"a".repeat(32),plan:{}});
   }
   await flush();await button.listeners.click();await flush();
  }
  if(mode==="revisit"){
    const reopen=find("Review saved Canvas assignments");
    await reopen.listeners.click();await reopen.listeners.click();await flush();
  }
  outcomes[mode]={before,requests,text:transcript.textContent,calls:page.calls.map(x=>x.cmd)};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode, row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                self.assertEqual(row['before'], 1)
                expected = [dict(canvas_action='saved-assignments')]
                if mode != 'ineligible':
                    fields = dict(saved_assignment_ticket='a'*32,saved_action='day')
                    if mode.startswith('exclusion'):
                        fields['work_exclusion']=dict(start='2030-12-03T12:00:00Z',end='2030-12-03T15:00:00Z')
                    expected.append(fields)
                if mode == 'retired':
                    expected.append(dict(cancel=True))
                if mode == 'revisit':
                    expected.append(dict(canvas_action='saved-assignments'))
                self.assertEqual(row['requests'], expected)
                self.assertEqual(row['calls'], ['model-status','chat-clear'] if mode=='retired' else ['model-status'])
                self.assertEqual('Day proposal with Canvas' in row['text'], mode in ('approved','exclusion','grouped','revisit'))
                if mode=='approved':
                    self.assertIn('30 of 45 minutes placed', row['text'])
                    self.assertIn('15 minutes unplaced', row['text'])
                    self.assertIn('Up to 10 more minutes could fit', row['text'])
                if mode=='grouped':
                    self.assertIn('More planning issues (3)', row['text'])
                    self.assertIn('3 · Applicability needs review', row['text'])
                if mode.startswith('grouped-'):
                    self.assertNotIn('More planning issues', row['text'])
                    self.assertNotIn('hidden-personal-title', row['text'])
                if mode=='exclusion':
                    self.assertIn('Flexible work kept out of', row['text'])
