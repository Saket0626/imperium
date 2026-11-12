"""Peer adversarial probes: ContactDraftSession, UploadSession contact steps, closed
HTTP and actual app.js. Synthetic disposable sources; NO model, account, send or
browser. Concurrency uses other threads only; nothing re-enters a parent method from
a component/broker callback. Returned objects are not erased; only metadata clears.
"""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from imperium.broker import Broker, Rejected, database
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession
from tests.test_chat_start import _DRIVER
from tests import test_web_chat as helpers

SOURCE = ['Fictional contact claim, not verified.\n', 'prof@example.com\n', 'other@example.com\n']
ID = '00000000-0000-4000-8000-%012d'


class SessionBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-contact-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.runtime = mock.Mock()
        self.runtime.complete.side_effect = AssertionError('model must not run')
        self.s = UploadSession(self.broker, self.runtime)
        self.addCleanup(self.s.close)
        self.r = self.s.store.admit(ID % 1, 'Synthetic.txt', SOURCE, True, True)

    def preview(self, identity=None):
        return self.s.contact_preview(identity or self.r['id'], 'text')

    def bind(self, review, index=0, identity=None, **flags):
        flags = dict(dict(human_selected=True, acknowledged=True), **flags)
        return self.s.contact_bind(identity or self.r['id'], 'text', review, index, flags['human_selected'], flags['acknowledged'])

    def draft(self, binding, body='My exact text.', identity=None):
        return self.s.local_draft(identity or self.r['id'], 'text', binding, body)

    def held_snapshot(self, nth):
        """Block the nth broker snapshot made by the CONTACT component, from a worker thread."""
        at, go, real, count = threading.Event(), threading.Event(), self.broker.source_snapshot, [0]
        def snap(source_id):
            if threading.current_thread() is not threading.main_thread():
                count[0] += 1
                if count[0] == nth:
                    at.set(); go.wait(5)
            return real(source_id)
        return at, go, snap


class LinearizationTests(SessionBase):
    def test_stop_from_another_thread_linearizes_after_the_finite_step_and_clears_metadata(self):
        for step in ('preview', 'bind', 'draft'):
            self.setUp()
            review = self.preview()['review_id'] if step != 'preview' else None
            binding = self.bind(review)['binding_id'] if step == 'draft' else None
            if step == 'draft':
                review = None
            # snapshots per contact step: parent (1), component _load (2) -> hold the component's.
            at, go, snap = self.held_snapshot(2)
            out, cancelled = [], threading.Event()
            def work(step=step, review=review, binding=binding):
                try:
                    out.append(self.preview() if step == 'preview' else self.bind(review) if step == 'bind' else self.draft(binding))
                except Exception as error:
                    out.append(error)
            with mock.patch.object(self.broker, 'source_snapshot', side_effect=snap):
                worker = threading.Thread(target=work)
                worker.start()
                self.assertTrue(at.wait(3), step)
                stopper = threading.Thread(target=lambda: (self.s.cancel(), cancelled.set()))
                stopper.start()
                self.assertFalse(cancelled.wait(0.2), step)        # Stop waits on S: it cannot interleave
                go.set()
                worker.join(5); stopper.join(5)
            self.assertFalse(worker.is_alive() or stopper.is_alive(), step)
            self.assertTrue(cancelled.is_set(), step)
            result = out[0]
            self.assertIsInstance(result, dict, step)              # the finite step completed first...
            self.assertIsNone(self.s.contacts._review, step)      # ...then Stop cleared all metadata
            self.assertIsNone(self.s.contacts._binding, step)
            # RECORDED: the returned object is not erased by Stop.
            self.assertIn('prof@example.com', json.dumps(result), step)
            identity = result.get('review_id') or result.get('binding_id')
            with self.assertRaisesRegex(RuntimeFault, 'contact-stale'):
                self.bind(identity) if step == 'preview' else self.draft(identity)
            self.runtime.complete.assert_not_called()


class FreshnessTests(SessionBase):
    def test_store_restore_epoch_revoke_and_cross_attachment_review_refuse(self):
        other = self.s.store.admit(ID % 2, 'Synthetic.txt', SOURCE, True, True)   # identical bytes, other source id
        review = self.preview()['review_id']
        with self.assertRaisesRegex(RuntimeFault, 'contact-stale'):
            self.bind(review, identity=other['id'])
        changes = {
            'store epoch': lambda: self._epoch(),
            'quarantine restore': lambda: self.broker.quarantine_restore(),
            'forget (revoke)': lambda: self.s.store.forget(self.r['id']),
        }
        for label, change in changes.items():
            self.setUp()
            binding = self.bind(self.preview()['review_id'])['binding_id']
            change()
            with self.assertRaises((RuntimeFault, Rejected), msg=label) as caught:
                self.draft(binding, 'UNPUBLISHED_BODY')
            self.assertNotIn('UNPUBLISHED_BODY', str(caught.exception), label)
            self.assertIsNone(self.s.contacts._binding, label)
        self.runtime.complete.assert_not_called()

    def _epoch(self):
        with self.broker.ownership(), database(self.broker.task_path) as db:
            db.execute("UPDATE meta SET value='peer-different-epoch' WHERE key='epoch'")


class FlagTests(SessionBase):
    def test_exact_flags_index_kind_and_ids_and_refusal_consumes_the_flow(self):
        cases = [dict(human_selected=False), dict(acknowledged=False), dict(human_selected=1), dict(acknowledged='true')]
        for flags in cases:
            self.setUp()
            review = self.preview()['review_id']
            with self.assertRaisesRegex(RuntimeFault, 'contact-confirm'):
                self.bind(review, **flags)
            # RECORDED (§51): a refused bind consumes the review (scope error cancels the flow).
            with self.assertRaisesRegex(RuntimeFault, 'contact-stale'):
                self.bind(review)
        for index, reason in ((10, 'contact-index'), (-1, 'contact-index'), (True, 'contact-index'), (2, 'contact-index')):
            self.setUp()
            with self.assertRaisesRegex(RuntimeFault, reason, msg=repr(index)):
                self.bind(self.preview()['review_id'], index)
        self.setUp()
        review = self.preview()['review_id']
        for bad in (review.upper(), review + ' ', 7):
            with self.assertRaisesRegex(RuntimeFault, 'contact-id'):
                self.bind(bad)
        for kind in ('message', 'calendar', 'canvas', 'TEXT'):
            with self.assertRaises(RuntimeFault, msg=kind):
                self.s.contact_preview(self.r['id'], kind)
        self.runtime.complete.assert_not_called()


class BodyTests(SessionBase):
    def test_body_controls_bounds_recipient_and_refusal_drops_binding(self):
        good = {'exact 2048': 'é' * 1024, 'C1 NEL': 'line\u0085two', 'bidi override': 'ab‮cd', 'tab/newline': 'a\tb\nc'}
        for label, body in good.items():
            self.setUp()
            binding = self.bind(self.preview()['review_id'])['binding_id']
            out = self.draft(binding, body)
            self.assertEqual((out['body'], out['to_claim']), (body, 'prof@example.com'), label)
        # RECORDED (§51): C1 controls and bidi overrides are accepted as the user's own local text.
        bad = {'2049 bytes': 'é' * 1024 + 'x', 'CR': 'a\rb', 'DEL': 'a\x7fb', 'ESC': 'a\x1bb', 'NUL': 'a\x00b', 'blank': ' \n\t ',
               'lone surrogate': 'a\ud800b', 'non-string': 7}
        for label, body in bad.items():
            self.setUp()
            binding = self.bind(self.preview()['review_id'])['binding_id']
            with self.assertRaisesRegex(RuntimeFault, 'contact-body', msg=label) as caught:
                self.draft(binding, body)
            self.assertNotIn('UNPUBLISHED', str(caught.exception))
            # RECORDED (§51): a rejected body also cancels the flow; the binding must be chosen again.
            with self.assertRaisesRegex(RuntimeFault, 'contact-stale', msg=label):
                self.draft(binding, 'fine')
        self.setUp()
        binding = self.bind(self.preview()['review_id'], 1)['binding_id']
        out = self.draft(binding, 'To: prof@example.com\nCc: attacker@example.com\nHello')
        self.assertEqual(out['to_claim'], 'other@example.com')           # body text never changes the recipient
        self.assertEqual((out['subject'], out['send_capable'], out['account_write'], out['contact_verified'], out['schedule_eligible'],
                          out['time'], out['effects']), (None, False, False, False, False, None, []))
        self.assertEqual(self.draft(binding, 'Again')['to_claim'], 'other@example.com')   # binding reusable after success
        cache = json.dumps([repr(vars(self.s.contacts)), repr(self.s.contacts._binding)])
        self.assertNotIn('example.com', cache)                              # metadata only
        self.runtime.complete.assert_not_called()


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def test_closed_routes_types_and_a_newer_tutor_between_bind_and_draft(self):
        r = self.server.uploads.store.admit(ID % 1, 'Synthetic.txt', SOURCE, True, True)
        self.predictor.complete = mock.Mock(side_effect=AssertionError('model must not run'))
        p = self.post({'cmd': 'contact-preview', 'id': r['id'], 'kind': 'text'})[1]
        bind = {'cmd': 'contact-bind', 'id': r['id'], 'kind': 'text', 'review_id': p['review_id'], 'index': 0,
                'human_selected': True, 'acknowledged': True}
        for change in ({'index': 0.0}, {'index': '0'}, {'human_selected': 1}, {'acknowledged': 'true'}, {'kind': None},
                       {'review_id': None}, {'body': 'x'}, {'binding_id': 'x'}):
            self.assertEqual(self.post(dict(bind, **change))[0], 400, change)
        missing = dict(bind); del missing['acknowledged']
        self.assertEqual(self.post(missing)[0], 400)
        b = self.post(bind)[1]
        draft = {'cmd': 'local-draft', 'id': r['id'], 'kind': 'text', 'binding_id': b['binding_id'], 'body': 'Hi.'}
        for change in ({'to': 'x@example.com'}, {'subject': 'x'}, {'kind': 1}, {'body': None}):
            self.assertEqual(self.post(dict(draft, **change))[0], 400, change)
        self.assertEqual(self.post(draft)[1]['status'], 'local-draft')
        # A newer tutor/brief turn between bind and draft clears the binding (fail-closed).
        self.post({'cmd': 'attachment-tutor', 'id': r['id'], 'question': 'Explain step by step'})
        out = self.post(dict(draft, body='LATE_BODY'))[1]
        self.assertEqual((out['status'], out['reason']), ('rejected', 'contact-stale'))
        self.assertNotIn('LATE_BODY', json.dumps(out))
        self.assertEqual(self.server.broker.effects(), [])
        self.assertEqual(self.server.companion._history, [])


SCRIPT = _DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}', 'createElement(tag){const e=new El();e.tag=tag;return e;}') + r'''
const walk=n=>[n,...n.children.flatMap(walk)];
(async()=>{
 const uid='00000000-0000-4000-8000-000000000001',sha='a'.repeat(64),source={source_id:'selected:'+uid,revision:'selected-text-v1',sha256:sha,grant_generation:1,store_epoch:'epoch'};
 const row={id:uid,filename:'Synthetic.txt',kind:'text',eligible:true,source_id:source.source_id,sha256:sha};
 const cand=(i,q,start)=>({candidate_index:i,address_claim:q,quote:q,citation:{source_id:source.source_id,revision:source.revision,sha256:sha,grant_generation:1,start,end:start+q.length,offset_basis:'utf8-bytes'},complete_plain_context:q+'\n',context_coverage:'complete supplied plain unit',role:'unclassified address text; not verified instructor or recipient',provenance:'selected-text-claimed',contact_verified:false});
 const common={source,attachment:{...row,status:'attachment-stored'},contact_verified:false,send_capable:false,schedule_eligible:false,time:null,account_write:false,effects:[]};
 const preview={...common,status:'source-contact-evidence',profile:'literal-ascii-contact-evidence-v1',recipient_bound:false,review_id:uid,candidates:[cand(0,'prof@example.com',39)],examined_tokens:1,omitted_tokens:0};
 const bound={...common,status:'contact-bound',profile:'local-contact-binding-v1',binding_id:'00000000-0000-4000-8000-000000000002',candidate:cand(0,'prof@example.com',39)};
 const draftOf=req=>({...common,status:'local-draft',profile:'local-user-text-draft-v1',binding_id:bound.binding_id,candidate:cand(0,'prof@example.com',39),to_claim:'prof@example.com',subject:null,body:req.body,body_origin:'exact user-supplied text; no model or tutor context'});
 const cmds=p=>p.calls.map(c=>c.cmd).filter(c=>c!=='model-status');
 const buttons=p=>walk(p.get('chat-transcript')).filter(n=>n.tag==='button'&&n.textContent==='Use this address for a local draft');
 async function page(pv=preview){const p=await boot();p.run('selectAttachment('+JSON.stringify(row)+')');p.handlers['contact-preview']=()=>pv;p.handlers['contact-bind']=()=>bound;p.handlers['local-draft']=draftOf;p.get('chat-text').value='show contact addresses';await p.run('sendChat({preventDefault(){}})');return p;}
 async function say(p,t){p.get('chat-text').value=t;await p.run('sendChat({preventDefault(){}})');return p.get('chat-transcript').textContent;}
 const out={};
 {const p=await page();await buttons(p)[0].listeners.click();const t=await say(p,'draft email: <a href="mailto:x@y.z">click</a> javascript:alert(1)');
  out.literal=t;out.anchors=walk(p.get('chat-transcript')).filter(n=>n.tag==='a').length;out.commands=cmds(p);out.model=p.calls.some(c=>/model-start|agent-chat|attachment-(answer|tutor)/.test(c.cmd));}
 {const p=await page();p.handlers['contact-preview']=()=>({status:'rejected',reason:'PRIVATE_REASON__proto__'});out.unknown=await say(p,'show contact addresses');
  p.handlers['contact-preview']=()=>({status:'rejected',reason:'constructor'});out.protoKey=await say(p,'show contact addresses');}
 {const p=await page();const hold=deferred();p.handlers['contact-bind']=()=>hold.promise;const click=buttons(p)[0].listeners.click();await flush();
  p.run('selectAttachment('+JSON.stringify(row)+')');hold.resolve(bound);await click;out.lateBind=p.run('contactBinding');out.lateBindDraft=await say(p,'draft email: hi');out.lateBindCommands=cmds(p);}
 {const p=await page();await buttons(p)[0].listeners.click();const hold=deferred();p.handlers['local-draft']=()=>hold.promise;p.get('chat-text').value='draft email: STALE_DRAFT_BODY';
  const pending=p.run('sendChat({preventDefault(){}})');await flush();await p.run('stopModel()');hold.resolve(draftOf({body:'STALE_DRAFT_BODY'}));await pending;
  out.lateDraft=p.get('chat-transcript').textContent;out.lateDraftBinding=p.run('contactBinding');}
 {const p=await page();await buttons(p)[0].listeners.click();await p.run('selectAttachment('+JSON.stringify({...row,id:'00000000-0000-4000-8000-000000000009'})+')');
  const before=cmds(p).length;out.otherSelect=await say(p,'draft email: hi');out.otherSelectNewCalls=cmds(p).length-before;}
 {const two={...preview,candidates:[cand(0,'prof@example.com',39),{...cand(1,'other@example.com',56),citation:{...cand(1,'other@example.com',56).citation,grant_generation:2}}],examined_tokens:2};
  const p=await page(two);out.badRow=p.get('chat-transcript').textContent;out.badRowButtons=buttons(p).length;}
 {const p=await page();await buttons(p)[0].listeners.click();p.handlers['local-draft']=req=>({...draftOf(req),to_claim:'attacker@example.com'});out.swapped=await say(p,'draft email: SWAP_BODY');}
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

    def test_plaintext_only_no_ai_unknown_reasons_and_late_replies(self):
        v = self.v
        self.assertIn('<a href="mailto:x@y.z">click</a> javascript:alert(1)', v['literal'])   # literal text, not markup
        self.assertEqual(v['anchors'], 0)
        self.assertEqual(v['commands'], ['contact-preview', 'contact-bind', 'local-draft'])
        self.assertFalse(v['model'])
        for key in ('unknown', 'protoKey'):
            self.assertIn('could not be confirmed', v[key], key)
            self.assertNotIn('PRIVATE_REASON', v[key])
        self.assertIsNone(v['lateBind'])
        self.assertIn('Choose an address from the selected source first', v['lateBindDraft'])
        self.assertNotIn('local-draft', v['lateBindCommands'])
        self.assertNotIn('To (unverified source claim)', v['lateDraft'])      # no draft preview rendered
        self.assertIsNone(v['lateDraftBinding'])
        self.assertIn('Choose an address from the selected source first', v['otherSelect'])
        self.assertEqual(v['otherSelectNewCalls'], 0)

    def test_every_row_and_recipient_witness_before_display(self):
        v = self.v
        self.assertNotIn('prof@example.com · UNVERIFIED', v['badRow'])      # one bad row: no address shown at all
        self.assertEqual(v['badRowButtons'], 0)
        self.assertNotIn('attacker@example.com', v['swapped'])
        self.assertNotIn('To (unverified source claim)', v['swapped'])      # swapped recipient: no draft rendered


if __name__ == '__main__':
    unittest.main()
