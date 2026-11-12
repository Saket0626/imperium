"""Reusable absolute UTC exclusions with real store and allocation, no AI."""
from contextlib import closing
from datetime import timedelta
import copy,sqlite3,unittest
from unittest.mock import Mock
from imperium.broker import database
from imperium.planning_preferences import PlanningPreferences
from imperium.runtime import RuntimeFault
from tests import test_local_work_exclusion as fixtures
T,W=fixtures.T,fixtures.W


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        fixtures.AppliedTests.setUp(self);self.p=PlanningPreferences(self.b)
    def save_preference(self,**changes):
        fields=dict(note_id=self.r['id'],store_epoch=self.saved['store_epoch'],kind=self.r['kind'],
            text=self.r['text'],**W);fields.update(changes)
        return self.p.save(**fields,now=self.a._now,current=self.a.planning_guard())
    def selected(self):return self.save_preference()['records'][0]
    def test_constructor_inert_and_explicit_save_survives_new_component_without_auto_use(self):
        with database(self.b.task_path) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='local_planning_preferences'").fetchone())
        before=self.a.reviewed_plan();out=self.save_preference();row=out['records'][0]
        self.assertEqual(len(out),12);self.assertEqual(len(row),7)
        self.assertFalse(out['automatic_use']);self.assertFalse(out['model_use']);self.assertEqual(out['effects'],[])
        self.assertEqual(PlanningPreferences(self.b).read()['records'],[row]);self.assertEqual(self.a.reviewed_plan(),before)
        self.assertEqual(self.runtime.requests,[]);self.assertEqual(self.runtime.starts,0);self.assertEqual(self.a._history,[])
        with database(self.b.task_path) as db:
            columns=[r[1] for r in db.execute('PRAGMA table_info(local_planning_preferences)')]
            self.assertNotIn('text',columns)
    def test_duplicate_save_reuses_current_exact_record_without_consuming_capacity(self):
        first=self.save_preference();second=self.save_preference()
        self.assertEqual(first['records'],second['records'])
        self.assertEqual(second['status'],'planning-preference-already-saved');self.assertEqual(second['local_change'],'none')
        with database(self.b.task_path) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM local_planning_preferences').fetchone()[0],1)
    def test_writer_lock_and_stale_save_are_definite_not_applied(self):
        self.p.read()
        with closing(sqlite3.connect(self.b.task_path,timeout=0)) as writer:
            writer.execute('BEGIN IMMEDIATE')
            with self.assertRaises(RuntimeFault) as caught:self.selected()
            self.assertEqual(str(caught.exception),'planning-preference-save-not-applied')
            writer.rollback()
        self.m.forget(self.r['id'],self.saved['store_epoch'],self.r['kind'],self.r['text'])
        with self.assertRaises(RuntimeFault) as caught:self.selected()
        self.assertEqual(str(caught.exception),'planning-preference-save-not-applied')
        with database(self.b.task_path) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM local_planning_preferences').fetchone()[0],0)
    def test_explicit_reuse_applies_exact_saved_fields_only_once(self):
        row=self.selected();before=self.a.reviewed_plan();spy=Mock(wraps=self.a.reviewed_plan)
        out=self.p.plan(row,spy,self.a.planning_guard());spy.assert_called_once_with(W)
        self.assertEqual(set(out),{'status','preference','proposal','effects'})
        self.assertEqual(out['preference']['records'],[row]);self.assertFalse(out['proposal']['persisted'])
        self.assertEqual(out['proposal']['work_exclusion'],W);self.assertFalse(out['proposal']['allocation_uses_statement'])
        self.assertEqual(self.a.reviewed_plan(),before);self.assertEqual(self.p.read()['records'],[row])
        self.assertNotIn('NOTE_CANARY',str(out['proposal']['plan']));self.assertEqual(self.runtime.requests,[])
    def test_revoke_refuses_reuse_and_keeps_retained_row(self):
        row=self.selected();out=self.p.revoke(row)
        self.assertEqual(out['local_change'],'retrieval-excluded');self.assertEqual(self.p.read()['records'],[])
        spy=Mock()
        with self.assertRaises(RuntimeFault):self.p.plan(row,spy,self.a.planning_guard())
        spy.assert_not_called()
        with database(self.b.task_path) as db:
            self.assertEqual(db.execute('SELECT revoked FROM local_planning_preferences').fetchall()[0][0],1)
    def test_every_echo_field_is_bound_and_extra_fields_refuse_without_planning(self):
        row=self.selected()
        for key,value in [('id',self.r['id']),('note_id',row['id']),('store_epoch',row['id']),('kind','goal'),('text',row['text']+' '),('start','2030-12-03T10:01:00Z'),('end','2030-12-03T11:01:00Z'),('extra',True)]:
            bad=dict(row,**{key:value});spy=Mock()
            with self.subTest(key=key):
                with self.assertRaises(RuntimeFault):self.p.plan(bad,spy,self.a.planning_guard())
                spy.assert_not_called()
                with self.assertRaises(RuntimeFault):self.p.revoke(bad)
        self.assertEqual(self.p.read()['records'],[row])
    def test_note_forget_and_replacement_exclude_saved_proof(self):
        row=self.selected();self.m.replace(self.r['id'],self.saved['store_epoch'],self.r['kind'],self.r['text'],'Replacement')
        self.assertEqual(self.p.read()['records'],[])
        with self.assertRaises(RuntimeFault):self.p.plan(row,self.a.reviewed_plan,self.a.planning_guard())
        with database(self.b.task_path) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM local_planning_preferences').fetchone()[0],1)
    def test_revoke_during_real_planner_refuses_then_regrant_same_window_not_old_id(self):
        row=self.selected()
        def callback(window):
            result=self.a.reviewed_plan(window);self.p.revoke(row);return result
        with self.assertRaises(RuntimeFault):self.p.plan(row,callback,self.a.planning_guard())
        new=self.selected();self.assertNotEqual(new['id'],row['id'])
        with self.assertRaises(RuntimeFault):self.p.plan(row,self.a.reviewed_plan,self.a.planning_guard())
        self.assertEqual(self.p.plan(new,self.a.reviewed_plan,self.a.planning_guard())['status'],'saved-work-exclusion-plan')
    def test_clear_after_real_planner_and_unrelated_commit_refuse(self):
        row=self.selected()
        for action in ('clear','commit'):
            def callback(window):
                result=self.a.reviewed_plan(window)
                if action=='clear':self.a.clear()
                else:
                    with database(self.b.task_path) as db:db.execute("UPDATE meta SET value=value||'x' WHERE key='unused'");db.execute("INSERT OR REPLACE INTO meta VALUES('unrelated','changed')")
                return result
            with self.subTest(action=action):
                with self.assertRaises(RuntimeFault):self.p.plan(row,callback,self.a.planning_guard())
    def test_save_host_horizon_and_currentness_and_retention_capacity(self):
        for fields in (dict(start='2030-12-03T08:59:00Z'),dict(end='2030-12-04T09:01:00Z'),dict(start='2030-12-03T10:00:01Z')):
            with self.assertRaises(RuntimeFault):self.save_preference(**fields)
        guard=self.a.planning_guard();self.a.clear()
        with self.assertRaises(RuntimeFault):self.p.save(self.r['id'],self.saved['store_epoch'],self.r['kind'],self.r['text'],**W,now=self.a._now,current=guard)
        self.assertEqual(self.p.read()['records'],[])
        for _ in range(64):self.p.revoke(self.selected())
        with self.assertRaises(RuntimeFault):self.selected()
        self.assertEqual(self.p.read()['records'],[])
    def test_past_saved_window_still_inspectable_but_refuses_current_reuse(self):
        row=self.selected();self.a.clock=lambda:T(11)
        self.assertEqual(self.p.read()['records'],[row])
        with self.assertRaises(RuntimeFault):self.p.plan(row,self.a.reviewed_plan,self.a.planning_guard())
    def test_mutating_caller_proof_during_planner_does_not_change_frozen_selection(self):
        row=self.selected();original=copy.deepcopy(row)
        def callback(window):
            row['text']='MUTATED';row['end']='2030-12-03T12:00:00Z';return self.a.reviewed_plan(window)
        out=self.p.plan(row,callback,self.a.planning_guard())
        self.assertEqual(out['preference']['records'],[original]);self.assertEqual(out['proposal']['work_exclusion'],W)

if __name__=='__main__':unittest.main()
