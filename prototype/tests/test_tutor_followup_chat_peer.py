"""Peer probes: TutorFollowup wired into UploadSession, closed HTTP and actual app.js.

Synthetic disposable state and injected Mock completions only; no model, browser,
account or install. Gap probes use a SECOND thread at points where the session lock
is not held; nothing re-enters a parent method from a component clock or broker
callback (that would invert S -> L -> B). Prior model prose stays untrusted.
"""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from imperium.broker import Broker
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession
from tests.test_chat_start import _DRIVER
from tests import test_web_chat as helpers

SOURCE = ['Revenue290; expenses184.\n', 'Two days only; fictional exercise.\n']
GOOD = {'answer': 'Model reasoning: 290 - 184 = 106, two days only.', 'evidence_ids': ['u0'], 'limit_ids': ['u1']}
ID = '00000000-0000-4000-8000-%012d'


def completion(value=GOOD):
    return FixtureCompletion(json.dumps(value), 0.1)


class SessionBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-followup-chat-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.runtime = mock.Mock()
        self.runtime.complete.return_value = completion()
        self.s = UploadSession(self.broker, self.runtime)
        self.addCleanup(self.s.close)
        self.r = self.s.store.admit(ID % 1, 'Synthetic.txt', SOURCE, True, True)

    def tutor(self):
        return self.s.tutor(self.r['id'], 'Explain step by step')['followup']['turn_id']

    def follow(self, token, identity=None, question='Explain again'):
        return self.s.tutor_followup(identity or self.r['id'], token, question)


class GapTests(SessionBase):
    def test_cancel_from_another_thread_at_each_unlocked_gap_point_infers_nothing(self):
        for mode in ('start', 'followup'):
            for point in ('read-receipt', 'read-snapshot'):
                self.setUp()
                token = self.tutor() if mode == 'followup' else None
                self.runtime.complete.reset_mock()
                at, go = threading.Event(), threading.Event()
                real_receipt, real_snapshot = self.s.store.receipt, self.broker.source_snapshot
                counts = {'receipt': 0, 'snapshot': 0}
                def receipt(identity, real=real_receipt, point=point):
                    counts['receipt'] += 1
                    if point == 'read-receipt' and counts['receipt'] == 2:   # (1) under S in _text_turn; (2) in _read, S released
                        at.set(); go.wait(5)
                    return real(identity)
                def snapshot(source_id, real=real_snapshot, point=point):
                    counts['snapshot'] += 1
                    if point == 'read-snapshot' and counts['snapshot'] == 2:  # (1) component begin under S; (2) _read, S released
                        at.set(); go.wait(5)
                    return real(source_id)
                out = []
                def run(mode=mode, token=token):
                    try:
                        out.append(self.follow(token) if mode == 'followup' else self.s.tutor(self.r['id'], 'Explain step by step'))
                    except Exception as error:
                        out.append(str(error))
                with mock.patch.object(self.s.store, 'receipt', side_effect=receipt), \
                        mock.patch.object(self.broker, 'source_snapshot', side_effect=snapshot):
                    worker = threading.Thread(target=run)
                    worker.start()
                    self.assertTrue(at.wait(3), mode + '/' + point)
                    self.s.cancel()                       # main thread: S is free at this point
                    go.set()
                    worker.join(5)
                self.assertFalse(worker.is_alive(), mode + '/' + point)
                self.assertIsInstance(out[0], str, mode + '/' + point)
                self.assertIn('cancel', out[0], mode + '/' + point)
                self.runtime.complete.assert_not_called()
                self.assertIsNone(self.s.tutoring._turn)
                self.assertIsNotNone(self.tutor())           # a fresh turn still works


class InvalidationTests(SessionBase):
    def test_every_generation_bump_invalidates_and_non_turn_reads_are_recorded(self):
        actions = {
            'brief answer': lambda: self.s.answer(self.r['id'], 'Which period?'),
            'new tutor': lambda: self.s.tutor(self.r['id'], 'Explain step by step'),
            'message turn (refused)': lambda: self.s.message_turn(ID % 77, 'hello'),
            'prepare': lambda: self.s.prepare('Next.txt'),
            'forget unrelated': lambda: self.s.forget(self.s.store.admit(ID % 9, 'Other.txt', ['x'], True, True)['id']),
            'cancel': lambda: self.s.cancel(),
        }
        for label, action in actions.items():
            self.setUp()
            token = self.tutor()
            self.runtime.complete.return_value = FixtureCompletion('{"answer":"Two days","quote":"Two days only"}', 0.1) \
                if label == 'brief answer' else completion()
            try:
                action()
            except Exception:
                pass                                      # the refusal itself is not under test
            self.runtime.complete.return_value = completion()
            calls = self.runtime.complete.call_count
            with self.assertRaisesRegex(RuntimeFault, 'stale', msg=label):
                self.follow(token)
            self.assertEqual(self.runtime.complete.call_count, calls, label)
        # RECORDED (§46): a non-turn read (source links) neither bumps the generation nor
        # invalidates; only the client's any-other-chat rule drops the reference.
        self.setUp()
        token = self.tutor()
        self.s.links(self.r['id'], 'text')
        self.assertTrue(self.follow(token)['previous_turn_used'])


class PreparedTests(SessionBase):
    def test_prepared_but_never_run_and_pre_consume_refusals(self):
        token = self.tutor()
        self.runtime.complete.reset_mock()
        # Pre-consume refusals inside begin keep the context (no inference).
        for identity, question, reason in ((None, 'é' * 256 + 'x', 'source-question'), (None, 'a\x00b', 'source-question')):
            with self.assertRaisesRegex(RuntimeFault, reason):
                self.follow(token, identity, question)
        with self.assertRaisesRegex(RuntimeFault, 'tutor-followup-id'):
            self.follow(token.upper())
        self.runtime.complete.assert_not_called()
        self.assertTrue(self.follow(token)['previous_turn_used'])
        # begin() consumed under S, but _read fails before the prepared call runs: no inference,
        # and the component is cancelled because no newer session turn exists.
        token = self.s.tutoring._turn.identity
        self.runtime.complete.reset_mock()
        real = self.s.store.receipt
        count = [0]
        def receipt(identity):
            count[0] += 1
            if count[0] == 2:
                raise RuntimeFault('attachment-unknown')
            return real(identity)
        with mock.patch.object(self.s.store, 'receipt', side_effect=receipt):
            with self.assertRaisesRegex(RuntimeFault, 'attachment-unknown'):
                self.follow(token)
        self.runtime.complete.assert_not_called()
        self.assertIsNone(self.s.tutoring._turn)
        self.assertIsNone(self.s.tutoring._pending)
        with self.assertRaisesRegex(RuntimeFault, 'stale'):
            self.follow(token)


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def first(self, n=1):
        r = self.server.uploads.store.admit(ID % n, 'Synthetic.txt', SOURCE, True, True)
        self.predictor.complete = mock.Mock(return_value=completion())
        out = self.post({'cmd': 'attachment-tutor', 'id': r['id'], 'question': 'Explain step by step'})[1]
        return r, out

    def test_witness_closed_route_and_duplicate_concurrent_followups(self):
        r, out = self.first()
        key = out['followup']['source_key']
        c = out['evidence'][0]['citation']
        self.assertEqual(key, [r['source_id'], c['revision'], r['sha256'], c['grant_generation'], c['store_epoch']])
        token = out['followup']['turn_id']
        body = {'cmd': 'attachment-tutor-followup', 'id': r['id'], 'turn_id': token, 'question': 'Explain again'}
        for change in ({'turn_id': None}, {'question': 3}, {'kind': 'text'}, {'answer': 'injected'}):
            self.assertEqual(self.post(dict(body, **change))[0], 400, change)
        missing = dict(body); del missing['turn_id']
        self.assertEqual(self.post(missing)[0], 400)
        self.assertEqual(self.post(dict(body, turn_id=token.upper()))[1].get('reason'), 'tutor-followup-id')
        self.assertEqual(self.predictor.complete.call_count, 1)
        # Two concurrent follow-ups naming the same token: one consumes, the second's new
        # session turn cancels the first, and the second is stale. RECORDED (§46): neither
        # publishes, with exactly one dispatched inference.
        started, release, results = threading.Event(), threading.Event(), []
        def held(*_a, **_k):
            started.set(); release.wait(5)
            return completion()
        self.predictor.complete = mock.Mock(side_effect=held)
        worker = threading.Thread(target=lambda: results.append(self.post(body)[1]))
        worker.start()
        try:
            self.assertTrue(started.wait(3))
            second = self.post(body)[1]
        finally:
            release.set(); worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(second.get('reason'), 'tutor-followup-stale')
        self.assertNotEqual(results[0].get('status'), 'source-tutor-explanation')
        self.assertEqual(self.predictor.complete.call_count, 1)
        self.assertIsNone(self.server.uploads.tutoring._turn)
        self.assertEqual((self.server.broker.effects(), self.server.companion._history), ([], []))
        for text in (json.dumps(second), json.dumps(results[0])):
            self.assertNotIn(GOOD['answer'], text)


SCRIPT = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const sha='a'.repeat(64),row={id:'file',filename:'Synthetic.txt',kind:'text',eligible:true,source_id:'selected:file',sha256:sha};
 const enc=s=>new TextEncoder().encode(s).length;
 const cite=(id,text,start)=>({unit_id:id,quote:text,citation:{source_id:row.source_id,sha256:sha,revision:'selected-text-v1',start,end:start+enc(text),offset_basis:'utf8-bytes',grant_generation:1,store_epoch:'epoch'}});
 const tok=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
 const receipt=(n,prev,answer='A bounded explanation')=>({status:'source-tutor-explanation',profile:'selected-text-tutor-v1',authority:'unverified text-only interpretation',schedule_eligible:false,contact_verified:false,calculation_verified:false,time:null,effects:[],answer,attachment:{...row,status:'attachment-stored'},evidence:[cite('u0','Revenue290.\n',0)],qualifications:[],previous_turn_used:prev,followup:{turn_id:tok(n),source_key:[row.source_id,'selected-text-v1',sha,1,'epoch'],eligible_seconds:300,retention:'x'}});
 const cmds=p=>p.calls.map(c=>c.cmd).filter(c=>c!=='model-status');
 async function page(){const p=await boot();p.run('modelState="ready";selectAttachment('+JSON.stringify(row)+')');p.handlers['attachment-tutor']=()=>receipt(1,false);p.handlers['attachment-answer']=()=>({status:'insufficient-evidence'});p.handlers['source-links']=()=>({status:'links',links:[]});p.get('chat-text').value='Explain step by step';await p.run('sendChat({preventDefault(){}})');return p;}
 async function say(p,text,value){if(value!==undefined)p.handlers['attachment-tutor-followup']=()=>value;p.get('chat-text').value=text;await p.run('sendChat({preventDefault(){}})');return cmds(p).at(-1);}
 const out={cues:{},after:{},bad:{}};
 for(const text of ['Explain that again.','explain it again?','Why is that?','I still don’t understand','Can you explain that differently!','why is that wrong?','Explain again please','Don’t explain again','I still need the date']){
  const p=await page();out.cues[text]=await say(p,text,receipt(2,true));
 }
 {const p=await page();await say(p,'show source links');out.after.links=await say(p,'Explain again',receipt(2,true));}
 {const p=await page();await say(p,'Explain again',{status:'rejected',reason:'tutor-followup-stale'});out.after.refused=await say(p,'Explain again',receipt(3,true));out.after.refusedText=p.get('chat-transcript').textContent;}
 {const p=await page();p.run('selectAttachment('+JSON.stringify(row)+')');out.after.reselect=await say(p,'Explain again',receipt(2,true));}
 {const p=await page();const hold=deferred();p.handlers['attachment-tutor-followup']=()=>hold.promise;p.get('chat-text').value='Explain again';const pending=p.run('sendChat({preventDefault(){}})');await flush();
  p.get('chat-text').value='Explain again';await p.run('sendChat({preventDefault(){}})');out.after.busy=cmds(p);
  p.run('selectAttachment('+JSON.stringify(row)+')');hold.resolve(receipt(4,true,'LATE_SAME_ROW'));await pending;out.after.lateText=p.get('chat-transcript').textContent;out.after.lateContext=p.run('tutorContext');}
 {const p=await page();p.handlers['attachment-tutor']=()=>({...receipt(5,true),answer:'PREV_TRUE_ON_FRESH'});await say(p,'Explain step by step');out.bad.freshClaimsPrevious=p.get('chat-transcript').textContent;}
 {const p=await page();p.handlers['attachment-tutor']=()=>({status:'rejected',reason:'source-too-large-for-complete-context'});await say(p,'Explain step by step');out.bad.freshTooLarge=p.get('chat-transcript').textContent;}
 {const p=await page();const v=receipt(6,true,'KEY_EPOCH_SPLIT');v.followup.source_key[4]='other';await say(p,'Explain again',v);out.bad.keyEpoch=p.get('chat-transcript').textContent;out.bad.keyEpochContext=p.run('tutorContext');}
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

    def test_exact_cues_context_drops_and_no_automatic_retry(self):
        follow = {'Explain that again.', 'explain it again?', 'Why is that?', 'I still don’t understand', 'Can you explain that differently!'}
        for text, command in self.v['cues'].items():
            self.assertEqual(command, 'attachment-tutor-followup' if text in follow else 'attachment-answer', text)
        after = self.v['after']
        self.assertEqual(after['links'], 'attachment-answer')        # any other chat dropped the context
        self.assertEqual(after['refused'], 'attachment-answer')      # no automatic retry after a refusal
        self.assertIn('no longer available for follow-up', after['refusedText'])
        self.assertEqual(after['reselect'], 'attachment-answer')
        self.assertEqual(after['busy'], ['attachment-tutor', 'attachment-tutor-followup'])
        self.assertNotIn('LATE_SAME_ROW', after['lateText'])
        self.assertIsNone(after['lateContext'])

    def test_witness_mismatch_and_repaired_fresh_refusal_message(self):
        bad = self.v['bad']
        self.assertNotIn('PREV_TRUE_ON_FRESH', bad['freshClaimsPrevious'])
        self.assertNotIn('KEY_EPOCH_SPLIT', bad['keyEpoch'])
        self.assertIsNone(bad['keyEpochContext'])
        # PRIMARY strengthens the handed-back test to require the repaired neutral wording.
        self.assertIn("The complete source or follow-up context exceeds the context bound", bad['freshTooLarge'])
        self.assertIn('No explanation was displayed', bad['freshTooLarge'])


if __name__ == '__main__':
    unittest.main()
