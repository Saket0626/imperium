import hashlib
import json
import os
import sqlite3
import unittest
from unittest.mock import patch
from imperium.runtime import RuntimeFault
from imperium.broker import Busy
from tools.owned_state import StateLease, inspect_state
from tools.state_quarantine_closed import maintain_quarantine_pair
from tests import test_state_quarantine_closed as fixture_module


class MaintenanceTests(unittest.TestCase):
    def fixture(self):
        f=fixture_module.ClosedQuarantineTests('runTest');f.setUp();self.addCleanup(f.doCleanups)
        f.lease.mark_active();f.lease.close()
        return f

    def run_maintenance(self,f,ticket=None,**kwargs):
        return maintain_quarantine_pair(f.path,f.release,
            inspect_state(f.path,f.release) if ticket is None else ticket,
            f.raw,f.sha,f.inputs,human_confirmed=kwargs.get('human_confirmed',True))

    def test_commit_repeat_and_phase_isolation_preserve_history(self):
        f=self.fixture();before=f.rows(f.b.provider_path,'SELECT * FROM effects')
        history=f.rows(f.b.task_path,'SELECT id,outcome,issued,receipt FROM tasks')
        old=inspect_state(f.path,f.release)
        with patch.object(StateLease,'mark_clean',side_effect=AssertionError('never fake reaping')):
            result=self.run_maintenance(f,old)
        ticket=inspect_state(f.path,f.release)
        self.assertEqual(ticket['phase'],'quarantined');self.assertEqual(ticket['generation'],old['generation']+2)
        self.assertNotEqual(ticket['revision_id'],old['revision_id'])
        self.assertTrue(result['recovery_required']);self.assertFalse(result['ready_to_start']);self.assertFalse(result['consent_renewed'])
        self.assertEqual(before,f.rows(f.b.provider_path,'SELECT * FROM effects'))
        self.assertEqual(history,f.rows(f.b.task_path,'SELECT id,outcome,issued,receipt FROM tasks'))
        with StateLease(f.path,f.release) as lease:
            with self.assertRaises(RuntimeFault):lease.adopt(ticket)
        with StateLease(f.path,f.release) as lease:
            lease.adopt_for_maintenance(ticket)
            with self.assertRaises(RuntimeFault):lease.mark_active()
            with self.assertRaises(RuntimeFault):lease.mark_clean(owned_child_reaped=True)
        self.run_maintenance(f,ticket)
        self.assertEqual(inspect_state(f.path,f.release)['generation'],ticket['generation']+2)
        with self.assertRaises(RuntimeFault):self.run_maintenance(f,old)

    def assert_active_maintenance_cannot_claim_reaped(self,begin):
        f=self.fixture();ticket=inspect_state(f.path,f.release)
        with StateLease(f.path,f.release) as lease:
            lease.adopt_for_maintenance(ticket)
            if begin:lease.begin_maintenance()
            before=lease._ticket()
            with self.assertRaises(RuntimeFault):lease.mark_clean(owned_child_reaped=True)
            self.assertEqual(lease._ticket(),before)
            self.assertEqual(lease._read()[0]['phase'],'active')
            self.assertFalse(lease._poisoned)
            with self.assertRaises(RuntimeFault):lease.mark_active()
        ticket=inspect_state(f.path,f.release)
        with StateLease(f.path,f.release) as ordinary:
            with self.assertRaises(RuntimeFault):ordinary.adopt(ticket)
        self.assertEqual(inspect_state(f.path,f.release),ticket)

    def test_active_maintenance_cannot_mark_clean_before_begin(self):
        self.assert_active_maintenance_cannot_claim_reaped(False)

    def test_active_maintenance_cannot_mark_clean_after_begin(self):
        self.assert_active_maintenance_cannot_claim_reaped(True)

    def test_exact_ticket_and_literal_confirmation_refuse_without_mutation(self):
        f=self.fixture();ticket=inspect_state(f.path,f.release);before=f.snapshot()
        bad=[]
        for key,value in [('generation',True),('generation',ticket['generation']+1),('revision_id','00000000-0000-0000-0000-000000000000'),('marker_sha256','0'*64)]:
            altered=dict(ticket);altered[key]=value;bad.append(altered)
        bad.append(dict(ticket,extra=True))
        for offered in bad:
            with self.subTest(offered=offered):
                with self.assertRaises(RuntimeFault):self.run_maintenance(f,offered)
                self.assertEqual(before,f.snapshot())
        for flag in (False,1,None,'yes'):
            with self.subTest(flag=flag):
                with self.assertRaises(RuntimeFault):self.run_maintenance(f,ticket,human_confirmed=flag)
                self.assertEqual(before,f.snapshot())

    def test_clean_entry_wrong_catalog_and_busy_refuse_before_transition(self):
        f=self.fixture();ticket=inspect_state(f.path,f.release)
        before=f.snapshot()
        with f.b.ownership():
            with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-unavailable$'):self.run_maintenance(f,ticket)
        self.assertEqual(before,f.snapshot())
        with self.assertRaises(RuntimeFault):maintain_quarantine_pair(f.path,f.release,ticket,f.raw,'0'*64,f.inputs,human_confirmed=True)
        self.assertEqual(before,f.snapshot())
        # A second lease cannot enter while the state lease is held.
        with StateLease(f.path,f.release) as held:
            held.adopt_for_maintenance(ticket)
            with self.assertRaises(RuntimeFault):self.run_maintenance(f,ticket)
        fresh=fixture_module.ClosedQuarantineTests('runTest');fresh.setUp();self.addCleanup(fresh.doCleanups)
        fresh.lease.close();clean=inspect_state(fresh.path,fresh.release)
        with self.assertRaises(RuntimeFault):self.run_maintenance(fresh,clean)
        self.assertEqual(clean,inspect_state(fresh.path,fresh.release))

    def test_locks_held_and_old_ticket_consumed_before_any_write(self):
        from tools.state_quarantine_pair import quarantine_store_pair
        f=self.fixture();old=inspect_state(f.path,f.release)
        def checked(*args):
            with self.assertRaises(Busy):
                with f.b.ownership():pass
            # Read marker directly because inspect_state must be excluded by lease.
            marker=json.loads((f.path/'.imperium-owned-state.json').read_text())
            self.assertEqual(marker['phase'],'active');self.assertEqual(marker['generation'],old['generation']+1)
            with self.assertRaises(RuntimeFault):inspect_state(f.path,f.release)
            with self.assertRaises(RuntimeFault):self.run_maintenance(f,old)
            return quarantine_store_pair(*args)
        with patch('tools.state_quarantine_closed.quarantine_store_pair',side_effect=checked):self.run_maintenance(f,old)
        with f.b.ownership():pass

    def test_transition_exception_and_interrupt_matrix_recovers_without_clean(self):
        real=StateLease._write
        for stage in ('begin-before','begin-after','finish-before','finish-after'):
            for error in (ValueError,KeyboardInterrupt):
                with self.subTest(stage=stage,error=error):
                    f=self.fixture();provider=hashlib.sha256(f.b.provider_path.read_bytes()).hexdigest();old=inspect_state(f.path,f.release)
                    calls=[]
                    def fail(lease,record,initial=False):
                        calls.append(record['phase'])
                        chosen=(record['phase']=='active') if stage.startswith('begin') else (record['phase']=='quarantined')
                        if chosen and stage.endswith('before'):raise error()
                        result=real(lease,record,initial)
                        if chosen:raise error()
                        return result
                    with patch.object(StateLease,'_write',new=fail):
                        with self.assertRaises(error if error is KeyboardInterrupt else RuntimeFault):self.run_maintenance(f,old)
                    self.assertEqual(hashlib.sha256(f.b.provider_path.read_bytes()).hexdigest(),provider)
                    ticket=inspect_state(f.path,f.release);self.assertIn(ticket['phase'],('active','quarantined'))
                    self.assertNotEqual(ticket['phase'],'clean')
                    self.run_maintenance(f,ticket)
                    self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined')

    def test_sql_fault_postcheck_and_policy_failure_recover(self):
        from tools.state_quarantine_closed import _verify
        for stage in ('policy','write','postcheck'):
            for error in (ValueError,KeyboardInterrupt):
                with self.subTest(stage=stage,error=error):
                    f=self.fixture();provider=hashlib.sha256(f.b.provider_path.read_bytes()).hexdigest()
                    target={'policy':'_require_write_policy','write':'quarantine_store_pair','postcheck':'_verify'}[stage]
                    def fail(*args,**kwargs):
                        if stage!='postcheck' or kwargs.get('changed'):raise error()
                        return _verify(*args,**kwargs)
                    with patch('tools.state_quarantine_closed.'+target,side_effect=fail):
                        with self.assertRaises(error if error is KeyboardInterrupt else RuntimeFault):self.run_maintenance(f)
                    self.assertEqual(inspect_state(f.path,f.release)['phase'],'active')
                    self.assertEqual(hashlib.sha256(f.b.provider_path.read_bytes()).hexdigest(),provider)
                    self.assertEqual(f.rows(f.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('1' if stage=='postcheck' else '0',)])
                    self.run_maintenance(f)
                    self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined')

    def test_actual_marker_replace_failures_remain_nonclean_and_retry(self):
        replace=os.replace
        for number in (1,2):
            for after in (False,True):
                for error in (OSError,KeyboardInterrupt):
                    with self.subTest(number=number,after=after,error=error):
                        f=self.fixture();calls=[]
                        def failing(*args,**kwargs):
                            calls.append(True)
                            chosen=len(calls)==number
                            if chosen and not after:raise error()
                            result=replace(*args,**kwargs)
                            if chosen:raise error()
                            return result
                        with patch('tools.owned_state.os.replace',side_effect=failing):
                            with self.assertRaises(error if error is KeyboardInterrupt else RuntimeFault):self.run_maintenance(f)
                        self.assertIn(inspect_state(f.path,f.release)['phase'],('active','quarantined'))
                        self.run_maintenance(f)
                        self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined')

    def test_runtime_inspection_and_both_adoption_routes_refuse_phase(self):
        from tools.owned_runtime import OwnedRuntime
        f=self.fixture();self.run_maintenance(f);before=f.snapshot();visited=[]
        adopt=StateLease.adopt
        def checked(lease,ticket):
            visited.append(ticket['phase']);return adopt(lease,ticket)
        # Isolate phase gating from release verification: no release is built or approved.
        with patch('tools.owned_runtime.verified_launcher'),patch('tools.owned_runtime.verified_retained_launcher'),patch.object(StateLease,'adopt',new=checked),patch.object(OwnedRuntime,'_spawn',side_effect=AssertionError('must not spawn')):
            owner=OwnedRuntime(f.path.parent/'unbuilt-release',f.release,f.path)
            with self.assertRaises(RuntimeFault):owner.inspect_existing()
            for memory in (False,True):
                owner=OwnedRuntime(f.path.parent/'unbuilt-release',f.release,f.path)
                ack=dict(profile='owned-memory-state-adoption-v1' if memory else 'owned-empty-state-adoption-v1',inspection={},acknowledge_no_consent=True)
                ack['acknowledge_memory_reopen' if memory else 'acknowledge_empty_reopen']=True
                with self.assertRaises(RuntimeFault):
                    (owner.adopt_memory if memory else owner.adopt_empty)(ack)
        self.assertEqual(visited,['quarantined']*3);self.assertEqual(f.snapshot(),before)

    def test_real_commit_denial_busy_and_write_interrupt_rollback_then_retry(self):
        from tools.state_quarantine_closed import _require_write_policy
        from tools.state_quarantine_pair import quarantine_store_pair
        for stage in ('commit-denial','busy','write-interrupt'):
            with self.subTest(stage=stage):
                f=self.fixture();holders=[]
                before=f.rows(f.b.task_path,'SELECT * FROM grants')
                def policy(db):
                    _require_write_policy(db)
                    if stage=='commit-denial':
                        db.set_authorizer(lambda action,arg,*rest:sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_TRANSACTION and arg=='COMMIT' else sqlite3.SQLITE_OK)
                    if stage=='busy':
                        other=sqlite3.connect(f.b.task_path,timeout=0,isolation_level=None)
                        holders.append(other);other.execute('BEGIN IMMEDIATE').close()
                def write(tasks,*args):
                    if stage=='write-interrupt':
                        def trace(sql):
                            if sql.startswith('UPDATE main.grants'):
                                tasks.set_progress_handler(lambda:1,1)
                        tasks.set_trace_callback(trace)
                    return quarantine_store_pair(tasks,*args)
                try:
                    with patch('tools.state_quarantine_closed._require_write_policy',side_effect=policy),patch('tools.state_quarantine_closed.quarantine_store_pair',side_effect=write):
                        with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-outcome-unknown$'):self.run_maintenance(f)
                finally:
                    for db in holders:db.close()
                self.assertEqual(f.rows(f.b.task_path,'SELECT * FROM grants'),before)
                self.assertEqual(f.rows(f.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])
                self.assertEqual(inspect_state(f.path,f.release)['phase'],'active')
                self.run_maintenance(f)
                self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined')

    def test_connection_close_fault_is_unknown_and_does_not_finish(self):
        from contextlib import ExitStack
        real_connect=sqlite3.connect;real_callback=ExitStack.callback
        for error in (OSError,KeyboardInterrupt):
            with self.subTest(error=error):
                f=self.fixture();writable=[];closed=[]
                def connect(*args,**kwargs):
                    db=real_connect(*args,**kwargs)
                    if '?mode=rw' in str(args[0]):writable.append(db)
                    return db
                def callback(stack,cb,*args,**kwargs):
                    if getattr(cb,'__self__',None) in writable:
                        def close_then_fail():
                            cb(*args,**kwargs);closed.append(True);raise error()
                        return real_callback(stack,close_then_fail)
                    return real_callback(stack,cb,*args,**kwargs)
                with patch('tools.state_quarantine_closed.sqlite3.connect',side_effect=connect),patch.object(ExitStack,'callback',new=callback):
                    with self.assertRaises(error if error is KeyboardInterrupt else RuntimeFault):self.run_maintenance(f)
                self.assertEqual(closed,[True]);self.assertEqual(inspect_state(f.path,f.release)['phase'],'active')
                self.assertEqual(f.rows(f.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('1',)])
                self.run_maintenance(f)
                self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined')

    def test_history_notes_sources_and_canvas_permits_preserved(self):
        from imperium.canvas_account_sources import CanvasAccountSources
        f=fixture_module.ClosedQuarantineTests('runTest');f.setUp();self.addCleanup(f.doCleanups)
        def forbidden(*args):raise AssertionError('no network/credentials')
        session=CanvasAccountSources(f.b,'https://school.example.edu','42',forbidden,_client=forbidden)
        session.issue([dict(operation='course',course_id=71)],expected_generation=0,human_confirmed=True,allow_read=True,allow_storage=True)
        names=('sources','local_user_statements','canvas_api_permits')
        before={t:f.rows(f.b.task_path,'SELECT * FROM '+t) for t in names}
        f.lease.mark_active();f.lease.close();self.run_maintenance(f)
        self.assertEqual(before,{t:f.rows(f.b.task_path,'SELECT * FROM '+t) for t in names})
        self.assertEqual(session.snapshot()['phase'],'disabled')

    def test_idle_old_broker_history_writes_are_not_child_absence_proof(self):
        f=self.fixture();self.run_maintenance(f)
        before=f.rows(f.b.task_path,'SELECT count(*) FROM tasks')[0][0]
        t=f.b.prepare(dict(venue='synthetic',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2),'booking',200)
        self.assertEqual(f.rows(f.b.task_path,'SELECT count(*) FROM tasks')[0][0],before+1)
        with self.assertRaises(Exception):f.b.admit(t['id'])
        self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined')
        # Completion is point-in-time; re-entering performs fresh checks.
        self.run_maintenance(f)
        self.assertEqual(f.rows(f.b.task_path,'SELECT desired FROM tasks'),[('revoked',)]*(before+1))

if __name__=='__main__':unittest.main()
