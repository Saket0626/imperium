"""Atomic source-current occurrence planning records; synthetic/disposable only."""
import copy
import uuid
import unittest
from tests import test_calendar_admission as uploads
from tests import test_projection_candidates as f
from imperium.broker import database,Rejected
from imperium.reviewed_obligations import ReviewedObligations
from imperium.projection_review import ENGINE_PROFILE
from imperium.projection_candidates import projection_candidates

class ProjectionStoreTests(unittest.TestCase):
 setUp=uploads.CalendarAdmissionTests.setUp
 attach=uploads.CalendarAdmissionTests.attach
 def inputs(self):
    content,_,preview=f.ProjectionCandidateTests().build([f.MASTER,f.MOVE],[
        f._row('synthetic-weekly','2026-10-26T14:00:00Z','2026-11-09T16:00:00Z','2026-11-09T17:00:00Z'),
        f._row('synthetic-weekly','2026-11-16T14:00:00Z','2026-11-16T14:00:00Z','2026-11-16T15:00:00Z')])
    identity,receipt=self.attach(content.decode());snapshot=self.broker.source_snapshot(receipt['source_id'])
    rows=projection_candidates(preview,content,snapshot)['candidates']
    human=dict(title='Synthetic class',role='fixed-event',qualifier=None,applicability='applicable',signup='not-required',time_form='instant',date=None,start='2026-11-09T16:00:00Z',end='2026-11-09T17:00:00Z',earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
    context=dict(kind='calendar-instance-v1',instance_id=rows[0]['instance_id'],engine_profile=ENGINE_PROFILE,preview=preview)
    return identity,rows,human,context
 def admit(self,store,row,human,context):return store.admit(str(uuid.uuid4()),row['citation'],row['quote'],human,projection=context)
 def test_current_read_planning_and_cross_window_dedup(self):
    _,rows,human,ctx=self.inputs();store=ReviewedObligations(self.broker)
    first=self.admit(store,rows[0],human,ctx);later=copy.deepcopy(ctx);later['preview']['window_start']='2026-11-02T00:00:00Z'
    again=self.admit(store,rows[0],human,later)
    self.assertTrue(again['idempotent']);self.assertEqual(again['id'],first['id'])
    r=store.read([first['id']])['rows'][0]
    self.assertEqual(r['projection']['instance_id'],'synthetic-weekly\n2026-10-26T14:00:00Z')
    self.assertEqual([e['kind'] for e in r['projection']['evidence']],['master','override'])
    self.assertEqual(len(store.planning_inputs([first['id']])['hard']),1);self.assertEqual(self.broker.effects(),[])
 def test_instances_remain_distinct_and_changed_human_conflicts(self):
    _,rows,human,ctx=self.inputs();store=ReviewedObligations(self.broker)
    first=self.admit(store,rows[0],human,ctx)
    second=self.admit(store,rows[1],dict(human,start='2026-11-16T14:00:00Z',end='2026-11-16T15:00:00Z'),dict(ctx,instance_id=rows[1]['instance_id']))
    self.assertNotEqual(first['id'],second['id'])
    with self.assertRaisesRegex(Rejected,'review identity already used'):self.admit(store,rows[0],dict(human,title='Changed'),ctx)
    store.forget(first['id'])
    with self.assertRaises(Rejected):self.admit(store,rows[0],human,ctx)
 def test_source_forget_and_store_reopen_exclude_current_source(self):
    identity,rows,human,ctx=self.inputs();store=ReviewedObligations(self.broker);saved=self.admit(store,rows[0],human,ctx)
    self.assertEqual(len(ReviewedObligations(self.broker).read([saved['id']])['rows']),1)
    self.uploads.forget(identity,'calendar');self.assertEqual(store.read([saved['id']])['rows'],[])
    with self.assertRaises(Rejected):self.admit(store,rows[0],human,ctx)
 def test_tampered_profile_or_excluded_identity_writes_nothing(self):
    _,rows,human,ctx=self.inputs();store=ReviewedObligations(self.broker)
    invalid=[dict(ctx,engine_profile='other'),dict(ctx,instance_id='synthetic-weekly\n2026-11-02T14:00:00Z')]
    broken=copy.deepcopy(ctx);broken['preview']['evidence']=broken['preview']['evidence'][:1];invalid.append(broken)
    for item in invalid:
        with self.assertRaises(Rejected):self.admit(store,rows[0],human,item)
    self.assertEqual(store.inspect()['items'],[])
 def test_context_failure_is_atomic_and_corruption_drops_planning(self):
    _,rows,human,ctx=self.inputs();store=ReviewedObligations(self.broker)
    with database(self.broker.task_path) as db:db.execute("CREATE TRIGGER fail_projection BEFORE INSERT ON reviewed_projection_context BEGIN SELECT RAISE(ABORT,'synthetic'); END")
    import sqlite3
    with self.assertRaises(sqlite3.IntegrityError):self.admit(store,rows[0],human,ctx)
    self.assertEqual(store.inspect()['items'],[])
    with database(self.broker.task_path) as db:db.execute('DROP TRIGGER fail_projection')
    saved=self.admit(store,rows[0],human,ctx)
    with database(self.broker.task_path) as db:db.execute('UPDATE reviewed_projection_context SET context=?',('{bad',))
    self.assertEqual(store.read([saved['id']])['rows'],[])
    self.assertEqual(store.read([saved['id']])['omitted'][0]['reason'],'source-or-grant-stale')

 def test_missing_instance_metadata_cannot_fall_back_to_legacy_planning(self):
    _,rows,human,ctx=self.inputs();store=ReviewedObligations(self.broker);saved=self.admit(store,rows[0],human,ctx)
    with database(self.broker.task_path) as db:db.execute('DELETE FROM reviewed_projection_context WHERE review_id=?',(saved['id'],))
    self.assertEqual(store.planning_inputs([saved['id']])['hard'],[])
    self.assertEqual(store.read([saved['id']])['omitted'][0]['reason'],'source-or-grant-stale')
    with self.assertRaises(Rejected):store.admit(saved['id'],rows[0]['citation'],rows[0]['quote'],human)

 def test_epoch_change_and_explicit_restore_quarantine_remove_planning_authority(self):
    for mutation in ('epoch','quarantine'):
        with self.subTest(mutation=mutation):
            self.setUp()
            _,rows,human,ctx=self.inputs();store=ReviewedObligations(self.broker)
            saved=self.admit(store,rows[0],human,ctx)
            if mutation=='epoch':
                with self.broker.ownership(),database(self.broker.task_path) as db:
                    db.execute("UPDATE meta SET value='synthetic-new-epoch' WHERE key='epoch'")
                self.assertEqual(store.planning_inputs([saved['id']])['hard'],[])
            else:
                self.broker.quarantine_restore()
                with self.assertRaisesRegex(Rejected,'restore-unconfirmed'):
                    store.planning_inputs([saved['id']])
            self.assertEqual(self.broker.effects(),[])
