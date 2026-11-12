"""Peer adversarial probes: local-note supersession (LocalUserMemory.replace + actual app.js).

Synthetic disposable brokers/SQLite files, owned threads and connections, REAL localhost
HTTP via the disposable test server, and the fake Node DOM driver only. No model, browser,
account, external network, install, registry or settings. A replacement is caller-authored
local text, never a fact, identity or action authority.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
import unittest
import uuid
from unittest import mock

from imperium import local_user_memory as lum
from imperium.broker import Broker, database
from imperium.local_user_memory import LocalUserMemory
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-replace-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name)
        self.m = LocalUserMemory(self.b)

    def save(self, text='Synthetic A', kind='preference'):
        out = self.m.save(kind, text)
        return out['store_epoch'], out['records'][0]

    def replace(self, epoch, row, new_text, memory=None):
        return (memory or self.m).replace(row['id'], epoch, row['kind'], row['text'], new_text)

    def reason(self, fn):
        try:
            fn()
        except RuntimeFault as error:
            self.assertIsNone(error.__context__)
            return str(error)
        return 'ok'

    def rows(self):
        with database(self.b.task_path) as db:
            statements = db.execute('SELECT id,text,forgotten FROM local_user_statements ORDER BY rowid').fetchall()
            links = db.execute('SELECT old_id,new_id FROM local_user_supersessions ORDER BY rowid').fetchall()
        return [tuple(r) for r in statements], [tuple(r) for r in links]


class SequenceTests(Base):
    def test_chain_races_and_no_resurrection_after_forget(self):
        epoch, a = self.save()
        b = self.replace(epoch, a, 'Synthetic B')['records'][0]
        # Second replace of the already-superseded A, and forget of A, both refuse (A no longer current).
        self.assertEqual(self.reason(lambda: self.replace(epoch, a, 'Synthetic C')), 'local-memory-replace-not-applied')
        self.assertEqual(self.reason(lambda: self.m.forget(a['id'], epoch, a['kind'], a['text'])), 'local-memory-forget-not-applied')
        c = self.replace(epoch, b, 'Synthetic C')['records'][0]                  # chain A -> B -> C
        statements, links = self.rows()
        self.assertEqual(links, [(a['id'], b['id']), (b['id'], c['id'])])
        self.assertEqual([(t, f) for _, t, f in statements], [('Synthetic A', 1), ('Synthetic B', 1), ('Synthetic C', 0)])
        self.m.forget(c['id'], epoch, c['kind'], c['text'])
        self.assertEqual(self.m.read()['records'], [])                           # forgetting C never resurrects B or A
        self.assertEqual(self.reason(lambda: self.replace(epoch, c, 'Synthetic D')), 'local-memory-replace-not-applied')
        # A forget that wins first makes a later replace of the same row refuse, and vice versa.
        epoch, x = self.save('Synthetic X')
        self.m.forget(x['id'], epoch, x['kind'], x['text'])
        self.assertEqual(self.reason(lambda: self.replace(epoch, x, 'Synthetic Y')), 'local-memory-replace-not-applied')
        # An epoch change between the list and the replace is a definite non-application.
        epoch, z = self.save('Synthetic Z')
        with database(self.b.task_path) as db:
            db.execute("UPDATE meta SET value=? WHERE key='epoch'", (str(uuid.uuid4()),))
        self.assertEqual(self.reason(lambda: self.replace(epoch, z, 'Synthetic Z2')), 'local-memory-replace-not-applied')
        self.assertEqual(self.m.read()['records'], [])

    def test_threaded_same_row_contention_has_exactly_one_winner(self):
        epoch, a = self.save()
        # Broker() takes ownership at construction: build all six sequentially BEFORE any thread.
        memories = [LocalUserMemory(Broker(self.tmp.name)) for _ in range(6)]
        barrier, results, errors = threading.Barrier(6, timeout=5), [], []
        def worker(i):
            try:
                barrier.wait()
                results.append(self.reason(lambda: self.replace(epoch, a, 'Synthetic winner %d' % i, memories[i])))
            except BaseException as error:                                    # collected, never a silent hang
                errors.append(repr(error))
                barrier.abort()
        threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 6)
        self.assertEqual(results.count('ok'), 1, results)
        self.assertTrue(set(results) <= {'ok', 'local-memory-busy-not-applied', 'local-memory-replace-not-applied'}, results)
        statements, links = self.rows()
        self.assertEqual(len(self.m.read()['records']), 1)
        self.assertEqual(len(links), 1)
        self.assertEqual(sum(1 for _, _, f in statements if f == 0), 1)


class TransactionTests(Base):
    def test_raw_reader_mid_transaction_sees_only_committed_old_state(self):
        epoch, a = self.save()
        peer = LocalUserMemory(Broker(self.tmp.name))      # constructed before the held transaction
        seen, real = {}, lum.database
        class Proxy:
            def __init__(self, db):
                self._db = db
            def __getattr__(self, name):
                return getattr(self._db, name)
            def execute(self, sql, *args):
                result = self._db.execute(sql, *args)
                if sql.startswith('UPDATE local_user_statements SET forgotten=1'):
                    raw = sqlite3.connect(str(self.outer.b.task_path), timeout=0.2)
                    try:
                        seen['mid'] = raw.execute('SELECT text FROM local_user_statements WHERE forgotten=0').fetchall()
                    finally:
                        raw.close()
                    seen['peer_read'] = self.outer.reason(peer.read)
                return result
        Proxy.outer = self
        @contextmanager
        def wrapped(path):
            with real(path) as db:
                yield Proxy(db)
        with mock.patch.object(lum, 'database', wrapped):
            out = self.replace(epoch, a, 'Synthetic B')
        self.assertEqual(seen['mid'], [('Synthetic A',)])                        # never both, never neither
        self.assertEqual(seen['peer_read'], 'local-memory-unavailable-or-outcome-unknown')  # ownership busy -> read refuses
        self.assertEqual([r['text'] for r in self.m.read()['records']], ['Synthetic B'])
        self.assertEqual(out['target_id'], a['id'])

    def test_reader_lock_blocking_commit_is_reported_unknown_but_not_applied(self):
        epoch, a = self.save()
        reader = sqlite3.connect(str(self.b.task_path), isolation_level=None)
        try:
            reader.execute('BEGIN')
            reader.execute('SELECT * FROM local_user_statements').fetchall()      # holds SHARED until COMMIT
            # RECORDED (§70 R1): BEGIN IMMEDIATE succeeds, but COMMIT cannot escalate past the reader's
            # SHARED lock, so it times out. The outcome is honestly "unknown" although nothing committed.
            reason = self.reason(lambda: self.replace(epoch, a, 'Synthetic B'))
        finally:
            reader.execute('COMMIT'); reader.close()
        self.assertEqual(reason, 'local-memory-unavailable-or-outcome-unknown')
        self.assertEqual(self.m.read()['records'], [a])
        self.assertEqual(self.rows()[1], [])
        self.assertEqual(self.replace(epoch, a, 'Synthetic B')['records'][0]['text'], 'Synthetic B')


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def test_real_route_four_byte_maximum_boundary_and_closed_types(self):
        old, new = '\U0001F600' * 128, '\U0001F680' * 128                       # exactly 512 UTF-8 bytes each
        saved = self.post({'cmd': 'local-memory-save', 'kind': 'goal', 'text': old})[1]
        row = saved['records'][0]
        base = dict(cmd='local-memory-replace', selection_proof=row['selection_proof'], id=row['id'], store_epoch=saved['store_epoch'], kind='goal', text=old)
        for change in ({'new_text': 7}, {'new_text': None}, {'kind': ['goal']}, {'new_text': new, 'account': 'x'}):
            self.assertEqual(self.post(dict(base, **change))[0], 400, change)
        over = self.post(dict(base, new_text=new + 'x'))[1]
        self.assertEqual((over['status'], over['reason']), ('rejected', 'local-memory-invalid-not-applied'))
        same = self.post(dict(base, new_text=old))[1]
        self.assertEqual(same['reason'], 'local-memory-invalid-not-applied')
        out = self.post(dict(base, new_text=new))[1]
        self.assertEqual((out['status'], out['records'][0]['text'], out['target_id']), ('local-memory-replaced', new, row['id']))
        self.assertEqual(self.post({'cmd': 'local-memory-list'})[1]['records'], out['records'])
        self.assertEqual((self.predictor.requests, self.predictor.starts, self.server.companion._history), ([], 0, []))


SCRIPT = _DRIVER.split('(async()=>{')[0] + r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const A='00000000-0000-4000-8000-00000000000a',B='00000000-0000-4000-8000-00000000000b',N='00000000-0000-4000-8000-00000000000c',E='00000000-0000-4000-8000-0000000000e0';
const retention='Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.';
const packet=(status,records,change='none',target=null)=>({status,profile:'local-user-statements-launch-v2',store_epoch:E,scope:'this-local-Imperium-state',authority:'caller-authored-context-only',world_truth:'not-verified',completion:'not-tracked',local_change:change,records,target_id:target,retention,model_use:false,external_effects:[]});
const rows=[{id:A,kind:'preference',text:'Synthetic A',selection_proof:'f'.repeat(64)},{id:B,kind:'goal',text:'Synthetic B',selection_proof:'f'.repeat(64)}];
const buttons=(p,t)=>walk(p.get('chat-transcript')).filter(x=>x.textContent===t&&typeof x.listeners.click==='function');
const cmds=p=>p.calls.map(c=>c.cmd).filter(c=>c!=='model-status');
async function send(p,t){p.get('chat-text').value=t;await p.run('sendChat({preventDefault(){}})');}
async function page(){const p=await boot();p.run('modelState="ready"');p.handlers['agent-chat']=()=>({status:'answered',reply:'fixture',authority:'text-only',tool:'none'});
 p.handlers['local-memory-list']=()=>packet('local-memory-list',rows);p.handlers['local-memory-replace']=x=>packet('local-memory-replaced',[{id:N,kind:x.kind,text:x.new_text,selection_proof:'f'.repeat(64)}],'superseded',x.id);return p;}
(async()=>{
 const out={};
 // 1. Choosing A disables B's Replace; a forced click on B's listener cannot retarget the edit.
 {const p=await page();await send(p,'show local memory');const [ra,rb]=buttons(p,'Replace this local statement');ra.listeners.click();rb.listeners.click();
  out.cross={bDisabled:rb.disabled,edit:p.run('localMemoryEdit&&localMemoryEdit.id')};
  await send(p,'replace local note:Synthetic A2');out.cross.request=p.calls.find(c=>c.cmd==='local-memory-replace');
  // 2. Chain: the new row's Replace targets the NEW id.
  const [rn]=buttons(p,'Replace this local statement').filter(x=>!x.disabled);rn.listeners.click();await send(p,'replace local note:Synthetic A3');
  out.chain=p.calls.filter(c=>c.cmd==='local-memory-replace').map(c=>c.id);}
 // 3. A near-miss consumes the one-shot edit; the exact cue afterwards finds no selection.
 {const p=await page();await send(p,'show local memory');buttons(p,'Replace this local statement')[0].listeners.click();
  await send(p,'replace local note : Synthetic spaced');await send(p,'replace local note:Synthetic later');out.nearMiss={cmds:cmds(p),text:p.get('chat-transcript').textContent.includes('Choose Replace on a current saved local statement first')};}
 // 4. Identical text and an LS-containing text: notes only, no request; the edit is consumed either way.
 out.local={};
 for(const [name,t] of [['identical','replace local note:Synthetic A'],['separator','replace local note:Synthetic A']]){
  const p=await page();await send(p,'show local memory');buttons(p,'Replace this local statement')[0].listeners.click();await send(p,t);
  out.local[name]={cmds:cmds(p),edit:p.run('localMemoryEdit')};}
 // 5. Poisoned receipts: a SAVE-shaped success, or a replaced receipt naming the OTHER listed row.
 out.poison=[];
 for(const make of [x=>packet('local-memory-saved',[{id:N,kind:x.kind,text:x.new_text,selection_proof:'f'.repeat(64)}],'saved'),x=>packet('local-memory-replaced',[{id:N,kind:x.kind,text:x.new_text,selection_proof:'f'.repeat(64)}],'superseded',B),x=>packet('local-memory-replaced',[{id:B,kind:x.kind,text:x.new_text}],'superseded',x.id)]){
  const p=await page();p.handlers['local-memory-replace']=make;await send(p,'show local memory');buttons(p,'Replace this local statement')[0].listeners.click();
  await send(p,'replace local note:Synthetic A2');const text=p.get('chat-transcript').textContent;out.poison.push({claimed:text.includes('Replaced your local statement'),superseded:text.includes('Superseded by the newly saved'),busy:p.run('chatBusy')});}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exitCode=1;});
'''


class DOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = Path(__file__).resolve().parents[1] / 'ui' / 'app.js'
        result = subprocess.run(['node', '-e', SCRIPT, str(app)], capture_output=True, text=True, timeout=30)
        if result.returncode or not result.stdout:
            raise AssertionError(result.stderr[-2000:])
        cls.v = json.loads(result.stdout)

    def test_actual_app_edit_binding_one_shot_and_poisoned_receipts(self):
        v = self.v
        a, b, n = ('00000000-0000-4000-8000-00000000000' + c for c in 'abc')
        self.assertEqual((v['cross']['bDisabled'], v['cross']['edit']), (True, a))
        self.assertEqual(v['cross']['request'], dict(selection_proof='f'*64,cmd='local-memory-replace', id=a, store_epoch='00000000-0000-4000-8000-0000000000e0',
                                                     kind='preference', text='Synthetic A', new_text='Synthetic A2'))
        self.assertEqual(v['chain'], [a, n])
        self.assertEqual(v['nearMiss'], {'cmds': ['local-memory-list'], 'text': True})   # no replace, save or agent-chat
        for name, item in v['local'].items():
            self.assertEqual(item, {'cmds': ['local-memory-list'], 'edit': None}, name)
        save_shaped, other_target, reused_id = v['poison']
        for item in (save_shaped, other_target):
            self.assertEqual(item, {'claimed': False, 'superseded': False, 'busy': False})
        # Primary repair: a new id already present in this list is refused before prose.
        self.assertEqual(reused_id, {'claimed': False, 'superseded': False, 'busy': False})


if __name__ == '__main__':
    unittest.main()
